# Runs npm commands that rewrite .npmrc / package.json where the write cannot finish,
# and says what is left of the file. Usage: measure.py LABEL NPM_CLI OUTDIR
import hashlib, json, os, shutil, subprocess, sys, time
label, npm, out = sys.argv[1:]
os.makedirs(out + '/files', exist_ok=True)
BIG = os.environ['RUNNER_TEMP'] + '/work'
shutil.rmtree(BIG, ignore_errors=True)
os.makedirs(BIG + '/home'); os.makedirs(BIG + '/plain')
ENV = {'PATH': os.environ['PATH'], 'HOME': BIG + '/home', 'npm_config_cache': BIG + '/cache',
       'npm_config_update_notifier': 'false', 'npm_config_audit': 'false', 'npm_config_fund': 'false',
       'npm_config_offline': 'true', 'NO_COLOR': '1'}
FS = {'plain': BIG + '/plain', 'tmpfs': '/small/tmpfs', 'ext4': '/small/ext4'}

def npmrc(size):
    s = 'registry=https://registry.example.com/\nsave-exact=true\n//registry.example.com/:_authToken=${TOKEN}\n'
    i = 0
    while len(s) < size - 60:
        s += '@scope%03d:registry=https://npm%03d.example.com/\n' % (i, i); i += 1
    tail = '@pad:registry=https://npm.example.com/'
    return s + tail + 'x' * (size - len(s) - len(tail) - 1) + '\n'
def pkgjson(size):
    d = {'name': 'demo', 'version': '1.0.0', 'description': '', 'main': 'index.js', 'scripts': {'start': 'node index.js'}, 'keywords': [], 'author': '', 'license': 'ISC'}
    d['description'] = 'x' * (size - len(json.dumps(d, indent=2)) - 1)
    return json.dumps(d, indent=2) + '\n'

CMDS = {  # name: (file, argv after npm)
 'config set (user)':    ('.npmrc', lambda d: ['config', 'set', '--userconfig', d + '/.npmrc', 'fetch-retry-maxtimeout=120000']),
 'config set (project)': ('.npmrc', lambda d: ['config', 'set', '--location=project', 'fetch-retry-maxtimeout=120000']),
 'pkg set':              ('package.json', lambda d: ['pkg', 'set', 'scripts.test=node --test test/index.js']),
 'install --save':       ('package.json', lambda d: ['install', '--save', BIG + '/dep']),
 'install --save --package-lock-only': ('package.json', lambda d: ['install', '--save', '--package-lock-only', BIG + '/dep']),
 'version minor':        ('package.json', lambda d: ['version', '10.20.30-beta.1', '--no-git-tag-version']),
}
os.makedirs(BIG + '/dep')
open(BIG + '/dep/package.json', 'w').write('{"name":"dep","version":"1.0.0"}\n')

def empty(root):
    for e in os.listdir(root):
        p = root + '/' + e
        if e == 'lost+found': continue
        shutil.rmtree(p) if os.path.isdir(p) and not os.path.islink(p) else os.unlink(p)
    os.sync()
def avail(root):
    s = os.statvfs(root); return s.f_bavail * s.f_frsize
def fill(root, leave):
    fd = os.open(root + '/filler', os.O_WRONLY | os.O_CREAT, 0o644)
    for bs in (1 << 16, 4096):
        while True:
            try:
                if os.write(fd, b'\0' * bs) == 0: break
            except OSError: break
        os.fsync(fd)
    if leave:
        os.ftruncate(fd, os.fstat(fd).st_size - leave); os.fsync(fd)
    os.close(fd); os.sync()

rows = []
def run(cmd, fs, cond, size, rep, want=None, prep=None):
    root = FS[fs]; empty(root)
    d = root + '/p'; os.mkdir(d)
    name, argv = CMDS[cmd]
    if name == '.npmrc':
        open(d + '/package.json', 'w').write('{"name":"demo","version":"1.0.0"}\n')
    f = d + '/' + name
    before = (npmrc if name == '.npmrc' else pkgjson)(size).encode()
    open(f, 'wb').write(before); os.sync()
    if prep: prep(f)
    pre, bg = [], None
    if cond.startswith('free '): fill(root, int(cond.split()[1]))
    if cond == 'full, other writer':
        fill(root, 0)
        bg = subprocess.Popen([sys.executable, '-c', '''
import os,sys
fd=os.open(sys.argv[1],os.O_WRONLY|os.O_CREAT|os.O_APPEND,0o644)
while True:
    try: os.write(fd,b"log line\\n"*50)
    except OSError: pass
''', root + '/other.log']); time.sleep(0.3)
    if cond.startswith('limit '): pre = ['prlimit', '--fsize=' + cond.split()[1]]
    av = avail(root)
    p = subprocess.run(pre + ['node', npm] + argv(d), cwd=d, env=ENV, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
    if bg: bg.kill(); bg.wait()
    after = open(f, 'rb').read() if os.path.exists(f) else None
    msg = [l for l in p.stdout.decode(errors='replace').splitlines() if 'error' in l.lower()]
    if after is None: cls = 'GONE'
    elif after == before: cls = 'old kept'
    elif want is not None and after == want: cls = 'new complete'
    elif want is None: cls = 'control'
    elif len(after) == 0: cls = 'EMPTY'
    elif want.startswith(after): cls = 'CUT'
    else: cls = 'OTHER'
    stray = [e for e in os.listdir(d) if e not in (name, 'package.json', 'package-lock.json', 'node_modules')]
    r = dict(npm=label, cmd=cmd, fs=fs, cond=cond, avail=av, rep=rep, exit=p.returncode, before=len(before), want=len(want) if want is not None else len(after), after=None if after is None else len(after), result=cls, stray=stray, msg=' / '.join(msg[:3]))
    rows.append(r)
    n = '%03d' % len(rows)
    open(f'{out}/files/{n}.log', 'wb').write((json.dumps(r) + '\n').encode() + p.stdout)
    if after is not None: open(f'{out}/files/{n}.after', 'wb').write(after)
    return after

for cmd in CMDS:
    for size in (600, 4090):
        want = run(cmd, 'plain', 'control', size, 1)
        assert rows[-1]['exit'] == 0 and len(want) > size, rows[-1]
        for rep in (1, 2):
            run(cmd, 'plain', 'limit %d' % (len(want) // 2), size, rep, want)
            for fs in ('tmpfs', 'ext4'):
                for leave in (0, 4096): run(cmd, fs, 'free %d' % leave, size, rep, want)
for cmd in ('config set (user)', 'pkg set'):
    want = run(cmd, 'plain', 'control', 600, 1)
    for fs in ('tmpfs', 'ext4'):
        for rep in range(1, 11): run(cmd, fs, 'full, other writer', 600, rep, want)

# things a rename could break: symlinked file, bind-mounted file, mode
def link(f):
    os.rename(f, BIG + '/real-file'); os.symlink(BIG + '/real-file', f)
def bind(f):
    shutil.copy(f, BIG + '/bound-file'); subprocess.run(['sudo', 'mount', '--bind', BIG + '/bound-file', f], check=True)
for cmd in ('config set (user)', 'pkg set'):
    want = run(cmd, 'plain', 'control', 600, 1)
    run(cmd, 'plain', 'symlink', 600, 1, want, link)
    rows[-1]['msg'] += ' still a symlink: %s' % os.path.islink(FS['plain'] + '/p/' + CMDS[cmd][0])
    run(cmd, 'plain', 'bind mount', 600, 1, want, bind)
    subprocess.run(['sudo', 'umount', FS['plain'] + '/p/' + CMDS[cmd][0]], check=True)

keys = ['npm', 'cmd', 'fs', 'cond', 'avail', 'rep', 'exit', 'before', 'want', 'after', 'result', 'stray', 'msg']
with open(out + '/results.tsv', 'w') as fh:
    print(*keys, sep='\t', file=fh)
    for r in rows: print(*[r[k] for k in keys], sep='\t', file=fh)
print(open(out + '/results.tsv').read())
