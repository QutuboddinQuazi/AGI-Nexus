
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
