#!/usr/bin/env python
import argparse, json, os, sys, time, zipfile, subprocess, hashlib
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent.parent
BATCHES = [
("Project Foundation", []),
("Point C Completion", [1]),
("Core Stabilization", [1,2]),
("AI Gateway", [3]),
("Local AI", [3,4]),
("MCP STDIO", [4]),
("MCP HTTP", [4,6]),
("MCP Advanced", [6,7]),
("MCP Security", [6,7,8]),
("MCP-AI Integration", [4,5,9]),
("Repository Intelligence", [3,9]),
("Autonomous Development", [10,11]),
("Point B Data", [2,3]),
("Market Intelligence", [13]),
("Strategy Engine", [14]),
("AI Learning & Risk", [15]),
("Broker Foundation", [16]),
("Dashboard", [10,14,16]),
("Platform Integration", [12,17,18]),
("Final Validation", [19])
]

def now():
    return datetime.now(timezone.utc).isoformat()

def backup(batch):
    dest = ROOT/"backups"/"master_runner"/f"before_batch_{batch:02d}_{int(time.time())}.zip"
    excluded = {".git",".venv","venv","__pycache__","node_modules","backups"}
    with zipfile.ZipFile(dest,"w",zipfile.ZIP_DEFLATED) as z:
        for p in ROOT.rglob("*"):
            if p.is_file() and not any(x in excluded for x in p.relative_to(ROOT).parts):
                try: z.write(p,p.relative_to(ROOT))
                except OSError: pass
    return str(dest)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--plan",action="store_true")
    ap.add_argument("--run",action="store_true")
    args=ap.parse_args()
    logdir=ROOT/"logs"/"development"
    reportdir=ROOT/"reports"
    logdir.mkdir(parents=True,exist_ok=True)
    reportdir.mkdir(parents=True,exist_ok=True)
    manifest=ROOT/"reports"/"master_runner_manifest.json"
    statefile=ROOT/"reports"/"master_runner_progress.json"
    data={"project":"AGI Nexus","created_at":now(),"batches":[
        {"id":i,"name":n,"depends_on":d,"script":f"development_batches/batch_{i:02d}.py"}
        for i,(n,d) in enumerate(BATCHES,1)]}
    manifest.write_text(json.dumps(data,indent=2),encoding="utf-8")
    state={"started_at":now(),"status":"PLANNED","batches":[]}
    print("AGI NEXUS MASTER RUNNER")
    print("20 batches registered. No batch implementation is executed by --plan.")
    for i,(name,deps) in enumerate(BATCHES,1):
        print(f"{i:02d}. {name} | dependencies: {deps or 'none'}")
    if not args.run:
        print("\nPLAN ONLY. Runner framework and manifest created.")
        return
    completed=set()
    for i,(name,deps) in enumerate(BATCHES,1):
        entry={"id":i,"name":name,"started_at":now()}
        script=ROOT/"development_batches"/f"batch_{i:02d}.py"
        log=logdir/f"batch_{i:02d}.log"
        if not all(d in completed for d in deps):
            entry.update(status="BLOCKED",reason="Dependency validation not passed")
        elif not script.is_file():
            entry.update(status="BLOCKED",reason=f"Implementation script missing: {script}")
        else:
            try:
                snap=backup(i)
                with log.open("w",encoding="utf-8") as f:
                    f.write(f"Batch {i}: {name}\nBackup: {snap}\n")
                    p=subprocess.run([sys.executable,str(script)],cwd=ROOT,
                                     stdout=f,stderr=subprocess.STDOUT,timeout=1800)
                entry.update(status="PASS" if p.returncode==0 else "FAILED",
                             return_code=p.returncode,backup=snap,log=str(log))
                if p.returncode==0: completed.add(i)
            except Exception as e:
                entry.update(status="FAILED",reason=repr(e),log=str(log))
        entry["finished_at"]=now()
        state["batches"].append(entry)
        state["status"]="RUNNING"
        statefile.write_text(json.dumps(state,indent=2),encoding="utf-8")
        if entry["status"]!="PASS":
            state["status"]="STOPPED"
            state["stopped_at_batch"]=i
            break
    else:
        state["status"]="COMPLETED"
    state["finished_at"]=now()
    statefile.write_text(json.dumps(state,indent=2),encoding="utf-8")
    (reportdir/"master_runner_final_report.json").write_text(json.dumps(state,indent=2),encoding="utf-8")
    print("\nFINAL STATUS:",state["status"])
    print("Report:",reportdir/"master_runner_final_report.json")

if __name__=="__main__":
    main()
