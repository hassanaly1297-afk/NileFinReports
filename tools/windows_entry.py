"""Frozen entry point. Keep OCR worker argument protocol aligned with the launcher."""
import sys
from nilefinreports.cli import main

def dispatch(argv=None):
    args=list(sys.argv[1:] if argv is None else argv)
    if args in (['--verify-image-math-excluded'],['--verify-pillow-absent']):
        from importlib.util import find_spec
        if find_spec('PIL') is not None:
            print('Unexpected Pillow package in runtime',file=sys.stderr);return 2
        print('Pillow package absent');return 0
    if args[:2]==['-m','nilefinreports.ocr']:
        from nilefinreports.ocr import worker
        try:
            source,out,binary,count,lang,dpi,*options=args[2:]
            if len(options)>2 or options and options[0] not in ('0','1'):
                raise ValueError('Invalid OCR hybrid flag')
            worker(source,out,binary,int(count),lang,int(dpi),bool(options and options[0]=='1'),*([int(options[1])] if len(options)>1 else []))
        except Exception as exc:
            print(str(exc),file=sys.stderr);return 2
        return 0
    if not args or args==['--launcher']:
        from nilefinreports.launcher import main as launch
        launch();return 0
    # Restricted workers are Linux-only; fail closed, never fall through to a trusted mode.
    if args[:2] in (['-m','nilefinreports.cell_pdf'],['-m','nilefinreports.secure_pdf']):
        if sys.platform!='linux':
            print('Restricted worker requires Linux seccomp',file=sys.stderr);return 2
        import json
        try:
            if args[1]=='nilefinreports.secure_pdf':
                from nilefinreports.secure_pdf import worker
                if len(args)!=6:raise ValueError('Invalid PDF worker arguments')
                result=worker(int(args[2]),int(args[3]),args[4],int(args[5]))
            else:
                from nilefinreports.cell_pdf import worker,validate_regions
                if len(args)!=5 or args[4] not in ('0','1'):raise ValueError('Invalid cell worker arguments')
                result=worker(validate_regions(json.loads(args[2])),int(args[3]),args[4]=='1')
            print(json.dumps(result,ensure_ascii=False))
            return 0
        except Exception as exc:
            print(str(exc),file=sys.stderr);return 2
    return main(args)

if __name__=='__main__':
    raise SystemExit(dispatch())
