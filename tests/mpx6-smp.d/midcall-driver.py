#!/usr/bin/env python3
"""The instrumented build must explicitly request the strict midcall row."""
import pathlib,re,sys

def check(text):
    clean='\n'.join(l for l in text.splitlines() if not l.lstrip().startswith('#'))
    case=re.search(r'case \$\{SMP_BUILD_KERNEL:-shipped\} in(.*?)\besac\b',clean,re.S)
    if not case:return False
    body=case[1]
    test=re.search(r'\btest\)(.*?);;',body,re.S)
    shipped=re.search(r'\bshipped\)(.*?);;',body,re.S)
    call=re.search(r'python3 -I -B tests/mpx6-smp\.d/rows\.py "\$log" --kind build(.*?)(?:\|\| rc=1)',clean,re.S)
    return bool(test and shipped and 'midcall_args=(--midcall)' in test[1]
                and '--midcall' not in shipped[1] and re.search(r'^\s*midcall_args=\(\)',clean,re.M)
                and call and 'midcall_args[@]' in call[1])

def selftest():
    good='''midcall_args=()
case ${SMP_BUILD_KERNEL:-shipped} in
 shipped) ;;
 test) midcall_args=(--midcall) ;;
 *) exit 2 ;;
esac
python3 -I -B tests/mpx6-smp.d/rows.py "$log" --kind build ${midcall_args[@]} || rc=1
'''
    assert check(good)
    for label,bad in (
        ('missing request',good.replace('midcall_args=(--midcall)','midcall_args=()')),
        ('argument not forwarded',good.replace('${midcall_args[@]}','')),
        ('missing reset',good.replace('midcall_args=()\n','',1)),
        ('shipped asks the row',good.replace('shipped) ;;','shipped) midcall_args=(--midcall) ;;')),
        ('comment is no binding',good.replace('test) midcall_args=(--midcall) ;;','test) ;;\n# midcall_args=(--midcall)'))):
        assert not check(bad),label
        print('PASS MM-MIDCALL-DRIVER-SELFTEST '+label)
    print('PASS MM-MIDCALL-DRIVER-SELFTEST requested and forwarded')
    return 0

if sys.argv[1:]==['--selftest']:sys.exit(selftest())
root=pathlib.Path(sys.argv[1])
if check((root/'tests/mpx6-smp').read_text()):
    print('PASS MM-MIDCALL-DRIVER: instrumented build requests and forwards the strict row; shipped build does not')
else:
    print('FAIL MM-MIDCALL-DRIVER: instrumented build must request and forward --midcall')
    sys.exit(1)
