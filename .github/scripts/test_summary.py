#!/usr/bin/env python3
# Prints a per-reason report of skipped tests and a pass/fail summary from the
# surefire/failsafe XML reports. Assumptions without a message (JUnit's
# "assumption is not true", AssertJ's empty TestAbortedException) are resolved
# to the assume call site and its source line, read from the stack trace.
import collections
import glob
import os
import re
import sys
import xml.etree.ElementTree as ET

label = sys.argv[1] if len(sys.argv) > 1 else ''
FRAME = re.compile(r'at (io\.netty\.[\w.$]+)\.[\w$<>]+\(([\w$]+\.java):(\d+)\)')
GENERIC = ('', 'assumption is not true', 'assumption is not false', 'Assumption failed: assumption is not true',
           'Assumption failed: assumption is not false')

sources = {}
for root, dirs, names in os.walk('.'):
    dirs[:] = [d for d in dirs if d not in ('target', '.git', 'node_modules')]
    for n in names:
        if n.endswith('.java'):
            p = os.path.join(root, n)
            m = re.search(r'src/(?:test|main)/java/(.*)$', p)
            if m:
                sources.setdefault(m.group(1), p)


def call_site(text):
    for m in FRAME.finditer(text or ''):
        cls, fname, line = m.group(1), m.group(2), int(m.group(3))
        pkg = cls.rsplit('.', 1)[0]
        path = sources.get(pkg.replace('.', '/') + '/' + fname)
        if not path:
            continue
        try:
            with open(path, encoding='utf-8', errors='replace') as fh:
                src = fh.read().splitlines()[line - 1].strip()
        except (OSError, IndexError):
            src = ''
        return '%s:%d `%s`' % (fname, line, src[:110])
    return None


def reason_of(s):
    text = (s.text or '').strip()
    msg = (s.get('message') or '').strip()
    if not msg and text:
        msg = text.splitlines()[0]
    msg = re.sub(r'^org\.opentest4j\.TestAbortedException:\s*', '', msg).strip()
    m = re.match(r'^public .*?(\w+)\(.*\) (?:throws [\w.]+ )?is @Disabled$', msg)
    if m or msg.endswith('is @Disabled'):
        return '@Disabled in the upstream test source (no reason text)'
    if msg in GENERIC:
        site = call_site(text)
        if site:
            return 'assumption failed at ' + site
        return msg or 'aborted without message'
    return msg[:160]


tot = fail = err = skip = 0
reasons = collections.defaultdict(list)
files = (glob.glob('**/target/surefire-reports/TEST-*.xml', recursive=True)
         + glob.glob('**/target/failsafe-reports/TEST-*.xml', recursive=True))
for f in files:
    try:
        root = ET.parse(f).getroot()
    except Exception:
        continue
    for tc in root.iter('testcase'):
        tot += 1
        if tc.find('failure') is not None:
            fail += 1
        elif tc.find('error') is not None:
            err += 1
        s = tc.find('skipped')
        if s is not None:
            skip += 1
            name = tc.get('classname', '').split('.')[-1] + '.' + re.split(r'[(\[{]', tc.get('name', ''))[0]
            reasons[reason_of(s)].append(name)

print('Skipped tests by reason (%d skipped, %d distinct reasons):' % (skip, len(reasons)))
for msg, tests in sorted(reasons.items(), key=lambda kv: -len(kv[1]))[:70]:
    uniq = sorted(set(tests))
    more = ' +%d more' % (len(uniq) - 4) if len(uniq) > 4 else ''
    print('  SKIPPED x%d reason="%s" tests: %s%s' % (len(tests), msg, ', '.join(uniq[:4]), more))
if os.path.isdir('testsuite-http2/target'):
    print('NOTE h2spec: cases reported "ignored" are the <excludeSpecs> listed by upstream in testsuite-http2/pom.xml')
print('TEST SUMMARY (%s): %d report files, tests run=%d, passed=%d, failures=%d, errors=%d, skipped=%d'
      % (label, len(files), tot, tot - fail - err - skip, fail, err, skip))
