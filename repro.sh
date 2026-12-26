# The steps of the issue, run as they are written there. Needs bash, no root.
npm() { node "$NPM_CLI" "$@"; }
cd "$(mktemp -d)"
set -v
npm -v
npm init -y > /dev/null
npm pkg set description="$(printf 'x%.0s' {1..1500})"
wc -c package.json
(ulimit -f 1; npm pkg set license=MIT); echo "exit $?"
wc -c package.json
npm pkg get name; echo "exit $?"

for i in {1..40}; do echo "@scope$i:registry=https://npm.example.com/"; done > npmrc
echo '//npm.example.com/:_authToken=${TOKEN}' >> npmrc
wc npmrc
(ulimit -f 1; npm config set --userconfig ./npmrc fetch-retries=5); echo "exit $?"
wc npmrc
tail -n 2 npmrc
