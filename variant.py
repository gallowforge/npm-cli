# Two candidate changes, applied to a checkout of npm/cli for comparison only.
import sys
variant, root = sys.argv[1:]
cfg = root + '/workspaces/config/lib/index.js'
pkg = root + '/node_modules/@npmcli/package-json/lib/index.js'
TMP = '''
const tmpRename = async (file, data) => {
  const fsp = require('node:fs/promises')
  const target = await fsp.realpath(file).catch(() => file)
  const mode = await fsp.stat(target).then(s => s.mode & 0o777, () => undefined)
  const tmp = `${target}.${process.pid}.tmp`
  try {
    await fsp.writeFile(tmp, data, { mode, flag: 'wx' })
    await fsp.rename(tmp, target)
  } catch (err) {
    await fsp.unlink(tmp).catch(() => {})
    throw err
  }
}
'''
def sub(path, old, new, tail=''):
    s = open(path).read()
    assert s.count(old) == 1, (path, s.count(old))
    open(path, 'w').write(s.replace(old, new) + tail)
C, P = "await writeFile(conf.source, iniData, 'utf8')", "await writeFile(this.filename, fileContent)"
if variant == 'head-wfa':
    sub(cfg, C, "await require('write-file-atomic')(conf.source, iniData, 'utf8')")
    sub(pkg, P, "await require('write-file-atomic')(this.filename, fileContent)")
elif variant == 'head-tmp':
    sub(cfg, C, "await tmpRename(conf.source, iniData)", TMP)
    sub(pkg, P, "await tmpRename(this.filename, fileContent)", TMP)
