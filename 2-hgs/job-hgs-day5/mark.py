import json, sys
K=["git","python","uv","make","shims_python","shims_docker","pg_binaries","pg_initdb","pg_service","pg_running","pg_role","pg_db","env_vars","clone","make_up","seed_rows","keys","pytest_seed"]
what=sys.argv[1]
for n in sys.argv[2:]:
    p=f"state/vm{n}.json"; s=json.load(open(p))
    if what=="dev": s["steps"].update({k:"OK" for k in K}); s["status"]="running"; s["note"]="dev env done (ALL DONE, seed rows + pytest OK); Edge bookmark + VS Code pending"
    if what=="vscode": s["steps"]["vscode_task"]="OK"; s["note"]="dev env + VS Code task done; Edge bookmark pending"
    if what=="edge": s["steps"]["edge_bookmark"]="OK"; s["note"]="Edge Day 5 bookmark done"
    if all(s["steps"].get(k)=="OK" for k in K+["edge_bookmark","vscode_task"]): s["status"]="done"; s["note"]="all three parts done, lab stopped"
    json.dump(s,open(p,"w"))
