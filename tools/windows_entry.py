"""Frozen entry point. Keep OCR worker argument protocol aligned with the launcher."""
import sys
from nilefinreports.cli import main

def dispatch(argv=None):
    args=list(sys.argv[1:] if argv is None else argv)
    if args==['--verify-image-math-excluded']:
        # Compensating mitigation for the frozen bundle only; not a pip-audit waiver.
        from importlib.util import find_spec
        for module in ('PIL.ImageMath','PIL._imagingmath'):
            if find_spec(module) is not None:
                print('Unneeded ImageMath component present: '+module,file=sys.stderr);return 2
        print('ImageMath Python and native modules absent');return 0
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
        print('Restricted worker is not available in the Windows package',file=sys.stderr);return 2
    return main(args)

if __name__=='__main__':
    raise SystemExit(dispatch())
