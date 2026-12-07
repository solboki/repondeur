#!/bin/sh
# Builds the Sailfish OS package (noarch RPM) and the source archive in dist/.
# Run it on a Debian or Ubuntu computer:
#   sudo apt install rpm
# GitHub Actions runs it too (.github/workflows/build-rpm.yml). RELEASE, when
# set, replaces the package Release (test builds: 0.ci<run number>).
set -e
cd "$(dirname "$0")"
V=$(awk '/^Version:/ {print $2}' rpm/repondeur.spec)
R=${RELEASE:-$(awk '/^Release:/ {print $2}' rpm/repondeur.spec | sed 's/.*:\([0-9]*\)}$/\1/')}
TOP=$(pwd)

rm -rf dist rpmbuild
mkdir -p dist rpmbuild/SOURCES
tar --transform "s,^\.,repondeur-$V," \
    --exclude=./dist --exclude=./rpmbuild --exclude=./.git \
    --exclude=./.github --exclude='__pycache__' \
    -czf "rpmbuild/SOURCES/repondeur-$V.tar.gz" .
cp "rpmbuild/SOURCES/repondeur-$V.tar.gz" dist/
# gzip payload: readable by the rpm of every Sailfish OS release.
# --nodeps: the dependencies are those of Sailfish OS, not of this computer.
rpmbuild --define "_topdir $TOP/rpmbuild" --define "release_override $R" \
    --define "_binary_payload w9.gzdio" --nodeps -bb rpm/repondeur.spec
cp rpmbuild/RPMS/noarch/repondeur-$V-$R.noarch.rpm dist/
rm -rf rpmbuild
ls -l dist
