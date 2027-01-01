#!/usr/bin/env python3
"""Compiles every object of some ninja builds again, elsewhere, with other flags.

usage: pgo_objects.py <out dir> <compiler or -> <extra flags> <ninja build dir>...
"""
import concurrent.futures as cf, os, re, shlex, subprocess, sys
out, compiler, extra = sys.argv[1], sys.argv[2], sys.argv[3]
jobs = []
for build in sys.argv[4:]:
    build = os.path.realpath(build)
    for line in subprocess.run(["ninja", "-C", build, "-t", "commands"], capture_output=True, text=True).stdout.splitlines():
        m = re.search(r" -o (\S+\.o(?:bj)?) -c (\S+\.(?:cpp|cc|c))", line)
        if not m or " && " in line and not line.startswith(":"): 
            if not m: continue
        src = m[2]
        obj = os.path.join(out, os.path.basename(build), m[1])
        line = re.sub(r" -MD\b| -MT \S+| -MF \S+", "", line).replace(" -o " + m[1], " -o " + obj)
        if compiler != "-" and src.endswith(".cpp"): line = re.sub(r"^\S*(?:c\+\+|g\+\+) ", compiler + " ", line)
        elif compiler != "-": line = re.sub(r"^\S*cc ", compiler.replace("g++", "gcc") + " ", line)
        jobs.append((build, obj, line + " " + extra, src))
def one(job):
    build, obj, line, src = job
    if os.path.exists(obj) and os.path.getmtime(obj) > os.path.getmtime(src): return None
    os.makedirs(os.path.dirname(obj), exist_ok=True)
    r = subprocess.run(line, shell=True, cwd=build, capture_output=True, text=True)
    return f"{src}: {r.stderr[-400:]}" if r.returncode else None
bad = 0
with cf.ThreadPoolExecutor(int(os.environ.get("J", "12"))) as pool:
    for e in pool.map(one, jobs):
        if e: bad += 1; print(e) if bad < 6 else None
print(len(jobs), "objects,", bad, "failed")
