import os, sys, json, shutil, asyncio
from pathlib import Path

ROOT = Path.cwd().resolve()
SERVER_DIR = ROOT / "app" / "mcp_servers"
SERVER = SERVER_DIR / "standalone_server.py"
CONFIG = ROOT / "data" / "mcp" / "connectors.json"
PYTHON = os.path.realpath(sys.executable)
NAMES = ("agi_repository", "agi_system")

if SERVER.exists():
    raise SystemExit("STOP: Server file already exists; no files changed.")

if CONFIG.exists():
    try:
        existing = json.loads(CONFIG.read_text())
    except Exception as e:
        raise SystemExit(f"STOP: Existing config cannot be read: {e}")
else:
    existing = {}

if not isinstance(existing, dict):
    raise SystemExit("STOP: Existing MCP config is not a JSON object.")

conflicts = [n for n in NAMES if n in existing]
if conflicts:
    raise SystemExit("STOP: Connector names already exist: " + ", ".join(conflicts))

SERVER_CODE = r'''
import sys,json,platform
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
MODE=sys.argv[1]

def result(s):
    return {"content":[{"type":"text","text":str(s)}]}

def safe_path(value):
    p=(ROOT/str(value)).resolve()
    if not p.is_relative_to(ROOT):
        raise ValueError("Path outside repository is forbidden")
    blocked={".git",".venv","__pycache__",".pytest_cache",
             "node_modules",".env","secrets","backups"}
    if any(x in blocked for x in p.relative_to(ROOT).parts):
        raise ValueError("Protected path")
    return p

def get_tools():
    if MODE=="repository":
        return [
          {"name":"list_files","description":"List safe repository files",
           "inputSchema":{"type":"object","properties":{"path":{"type":"string"}}}},
          {"name":"read_file","description":"Read a repository text file",
           "inputSchema":{"type":"object","properties":{"path":{"type":"string"}},"required":["path"]}}
        ]
    return [
      {"name":"system_status","description":"Get Python and platform status",
       "inputSchema":{"type":"object","properties":{}}},
      {"name":"project_summary","description":"Get AGI Nexus directory status",
       "inputSchema":{"type":"object","properties":{}}}
    ]

def call(name,args):
    if MODE=="repository":
        if name=="list_files":
            p=safe_path(args.get("path",""))
            if not p.is_dir(): raise ValueError("Directory not found")
            blocked={".git",".venv","__pycache__",".pytest_cache",
                     "node_modules",".env","secrets","backups"}
            return result("\n".join(
              ("DIR " if x.is_dir() else "FILE ")+x.name
              for x in sorted(p.iterdir()) if x.name not in blocked
            )[:20000])
        if name=="read_file":
            p=safe_path(args["path"])
            if not p.is_file(): raise ValueError("File not found")
            if p.stat().st_size>200000: raise ValueError("File exceeds 200 KB")
            return result(p.read_text(encoding="utf-8",errors="replace"))
    else:
        if name=="system_status":
            return result(json.dumps({
              "python":sys.version,"platform":platform.platform(),
              "architecture":platform.machine(),"project":str(ROOT)
            },indent=2))
        if name=="project_summary":
            return result(json.dumps({
              "project":"AGI Nexus",
              "directories":{d:(ROOT/d).is_dir()
                             for d in ["app","tests","scripts","data"]},
              "main_py":(ROOT/"main.py").is_file()
            },indent=2))
    raise ValueError("Unknown tool")

for line in sys.stdin:
    msg={}
    try:
        msg=json.loads(line)
        method=msg.get("method")
        ident=msg.get("id")
        out={}
        if method=="initialize":
            out={"protocolVersion":"2024-11-05",
                 "capabilities":{"tools":{}},
                 "serverInfo":{"name":"agi-nexus-"+MODE,"version":"1.0"}}
        elif method=="tools/list":
            out={"tools":get_tools()}
        elif method=="tools/call":
            p=msg.get("params",{})
            try: out=call(p.get("name"),p.get("arguments") or {})
            except Exception as e:
                out={"content":[{"type":"text","text":str(e)}],"isError":True}
        elif method=="ping": out={}
        else:
            if ident is None: continue
        if ident is not None:
            print(json.dumps({"jsonrpc":"2.0","id":ident,"result":out}),flush=True)
    except Exception as e:
        if msg.get("id") is not None:
            print(json.dumps({"jsonrpc":"2.0","id":msg["id"],
              "error":{"code":-32603,"message":str(e)}}),flush=True)
'''

SERVER_DIR.mkdir(parents=True, exist_ok=True)
SERVER.write_text(SERVER_CODE, encoding="utf-8")

# Preserve existing allowlist entries in this process.
old = [x.strip() for x in os.environ.get(
    "AGI_NEXUS_MCP_ALLOWED_COMMANDS","").split(",") if x.strip()]
if PYTHON not in old:
    old.append(PYTHON)
os.environ["AGI_NEXUS_MCP_ALLOWED_COMMANDS"] = ",".join(old)

# Preserve existing config with a timestamped backup.
if CONFIG.exists():
    import datetime
    stamp=datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup=CONFIG.with_name("connectors.backup_"+stamp+".json")
    shutil.copy2(CONFIG,backup)
    print("Backup:",backup)

from app.core.mcp_manager import MCPManager

async def main():
    manager=MCPManager(store_path=CONFIG)
    manager.register("agi_repository",[PYTHON,str(SERVER),"repository"])
    manager.register("agi_system",[PYTHON,str(SERVER),"system"])
    try:
        for name in NAMES:
            info=await manager.connect(name)
            tools=info.get("tools",[])
            if not tools:
                raise RuntimeError(name+" connected but exposed no tools")
            print("CONNECTED:",name)
            print("TOOLS:",", ".join(t["name"] for t in tools))
        print("SUCCESS: Both MCP servers connected and tools discovered.")
    finally:
        for name in NAMES:
            await manager.disconnect(name)

asyncio.run(main())

# Persist allowlist without deleting existing .bashrc content.
bashrc=Path.home()/".bashrc"
old_text=bashrc.read_text() if bashrc.exists() else ""
marker="# AGI_NEXUS_MCP_ALLOWLIST_APPEND"
if marker not in old_text:
    with bashrc.open("a") as f:
        f.write("\n"+marker+"\n")
        f.write('export AGI_NEXUS_MCP_ALLOWED_COMMANDS="${AGI_NEXUS_MCP_ALLOWED_COMMANDS:+${AGI_NEXUS_MCP_ALLOWED_COMMANDS},}'+PYTHON+'"\n')
print("ALLOWLIST: persistent shell entry added.")
print("CONFIG:",CONFIG)
