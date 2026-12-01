#!/usr/bin/env python3
"""Run the real backend and browser suites, preserving logs and a machine-readable result.

Usage (from project root): python tests/run_full_suite.py --install
Requirements: Python 3.10+, pip, online package access; Chromium via Playwright.
No persistent user database is modified: tests create temporary SQLite files.
"""
import argparse, datetime, importlib.util, json, pathlib, subprocess, sys, time, os, re

ROOT=pathlib.Path(__file__).resolve().parents[1]
OUT=ROOT/'test-results'
OUT.mkdir(parents=True,exist_ok=True)

def run(label,args,timeout=360):
    start=time.monotonic()
    with (OUT/(label+'.log')).open('w', encoding='utf-8') as log:
        log.write('Command: '+ ' '.join('python' if arg == sys.executable else arg for arg in args)+'\n')
        log.flush()
        env = dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONUNBUFFERED='1')
        p=subprocess.Popen(args,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,env=env)
        try:
            code=p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            code=124
            log.write('\nTIMEOUT\n')
            log.flush()
            if os.name == 'nt':
                subprocess.run(['taskkill','/PID',str(p.pid),'/T','/F'],stdout=log,stderr=subprocess.STDOUT,timeout=10)
            else:
                p.kill()
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                log.write('Child termination could not be confirmed.\n')
    # Keep machine-specific paths out of release test logs.
    log_file=OUT/(label+'.log')
    log_text=log_file.read_text(encoding='utf-8', errors='replace')
    log_text=log_text.replace(str(ROOT), '<PROJECT_DIR>')
    log_text=re.sub(r'(?i)[A-Z]:[\\/]Users[\\/][^\\/\s]+', '<USER_HOME>', log_text)
    log_text=re.sub(r'/home/[^/\s]+', '<USER_HOME>', log_text)
    log_file.write_text(log_text,encoding='utf-8')
    public_args=['python' if arg == sys.executable else arg for arg in args]
    entry={'label':label,'command':public_args,'exit_code':code,'status':'PASS' if code==0 else 'FAIL','duration_seconds':round(time.monotonic()-start,2)}
    print(f"{label}: {entry['status']} (exit {code})", flush=True)
    return entry

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--install',action='store_true',help='Attempt to install Flask, Playwright and Chromium before testing')
    ap.add_argument('--skip-browser',action='store_true')
    args=ap.parse_args()
    entries=[]
    if args.install:
        e=run('install_dependencies',[sys.executable,'-m','pip','install','-r','requirements-test.txt'],240)
        entries.append(e)
        if e['exit_code']!=0:
            print('Cannot install dependencies. Check internet access or pip configuration.')
        if e['exit_code']==0 and not args.skip_browser:
            entries.append(run('install_chromium',[sys.executable,'-m','playwright','install','chromium'],240))
    has_flask=importlib.util.find_spec('flask') is not None
    if not has_flask:
        entries.append({'label':'backend_unittest','status':'BLOCKED','reason':'Flask unavailable; see install_dependencies.log'})
        if not args.skip_browser:entries.append({'label':'browser_e2e','status':'BLOCKED','reason':'Flask unavailable'})
    else:
        entries.append(run('backend_unittest',[sys.executable,'-m','unittest','discover','-s','tests','-v']))
        if not args.skip_browser:
            if importlib.util.find_spec('playwright') is None:
                entries.append({'label':'browser_e2e','status':'BLOCKED','reason':'Playwright missing'})
            else:
                entries.append(run('browser_e2e',[sys.executable,'tests/browser_demo.py'],360))
        else:
            entries.append({'label':'browser_e2e','status':'NOT_RUN','reason':'--skip-browser requested'})
    output={'run_at_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(), 'python':sys.version,'results':entries}
    (OUT/'local_full_suite_results.json').write_text(json.dumps(output,indent=2),encoding='utf-8')
    failed=[r for r in entries if r['status']!='PASS']
    print('Result file:',OUT/'local_full_suite_results.json')
    return 1 if failed else 0
if __name__=='__main__':raise SystemExit(main())
