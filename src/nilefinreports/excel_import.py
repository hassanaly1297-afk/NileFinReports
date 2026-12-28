"""Bounded, explicit-trust canonical XLSX reader. No formulas or external workbooks."""
from datetime import date, datetime
from pathlib import Path, PurePosixPath
import zipfile
from .globaldb import FIELDS


def rows(path, *, trusted=False, columns=FIELDS, numeric_fields=frozenset({"value"}), input_sheet=None, allowed_sheets=(), column_aliases=None, alternative_input_sheet=None, alternative_allowed_sheets=()):
    if trusted is not True:
        raise ValueError('XLSX parsing requires --trusted-document; use CSV for untrusted input')
    p=Path(path)
    if p.suffix.lower() != '.xlsx' or not p.is_file() or p.stat().st_size>25_000_000:
        raise ValueError('Expected a trusted .xlsx file up to 25 MB')
    try:
        with zipfile.ZipFile(p) as z:
            entries=z.infolist()
            if len(entries)>2000 or sum(x.file_size for x in entries)>100_000_000:
                raise ValueError('XLSX exceeds expanded size or member limit')
            names=set()
            for e in entries:
                name=e.filename; parts=PurePosixPath(name).parts; low=name.lower()
                if name in names or name.startswith('/') or '\\' in name or '..' in parts or e.flag_bits&1 or e.file_size>50_000_000:
                    raise ValueError('Unsafe XLSX archive member')
                if low.startswith(('xl/externallinks/','xl/embeddings/','xl/activex/')) or 'vbaproject' in low:
                    raise ValueError('External links, embedded objects and macros are unsupported')
                names.add(name)
        from openpyxl import load_workbook
        import defusedxml  # require hardened XML parser with the optional dependency
        from openpyxl.xml import DEFUSEDXML
        if not DEFUSEDXML:
            raise ValueError('openpyxl hardened XML support unavailable')
        book=load_workbook(p,read_only=True,data_only=False,keep_links=False)
    except ImportError as exc:
        raise ValueError('Install optional Excel support: pip install nilefinreports[research]') from exc
    except (zipfile.BadZipFile, KeyError, OSError) as exc:
        raise ValueError('Invalid XLSX workbook') from exc
    try:
        if len(book.worksheets)==1:
            sheet=book.worksheets[0]
        elif input_sheet and input_sheet in book.sheetnames and set(book.sheetnames)<=set(allowed_sheets):
            # Only the canonical raw-data sheet is read; calculated output
            # sheets are never trusted as inputs.
            sheet=book[input_sheet]
        elif alternative_input_sheet and alternative_input_sheet in book.sheetnames and set(book.sheetnames)<=set(alternative_allowed_sheets):
            sheet=book[alternative_input_sheet]
        else:
            raise ValueError('Use exactly one worksheet with canonical fact columns or an exported batch workbook')
        if sheet.max_row is None or sheet.max_column is None or sheet.max_row>100001 or sheet.max_column!=len(columns):
            raise ValueError('Expected canonical columns and at most 100,000 rows')
        # Ignore potentially misleading declared dimensions; verify actual row width and count.
        sheet.reset_dimensions()
        it=sheet.iter_rows()
        header=next(it,())
        cols=[c.value for c in header]
        # Only an explicitly supplied complete alias schema is accepted. Never
        # mix canonical and translated columns or silently drop duplicate keys.
        if column_aliases and len(cols)==len(columns) and set(cols)==set(column_aliases):
            cols=[column_aliases[c] for c in cols]
        if len(cols)!=len(columns) or set(cols)!=set(columns):
            raise ValueError('XLSX headers must match the canonical CSV schema')
        for i,cells in enumerate(it,2):
            if i>100001 or len(cells)>len(columns):
                raise ValueError('Workbook exceeds row or column limit')
            if not any(c.value is not None for c in cells): continue
            if any(c.data_type in ('f','e','b') for c in cells):
                raise ValueError(f'Formula, error or boolean in row {i}; use reviewed literal values')
            result={k:'' for k in cols}
            for k,c in zip(cols,cells):
                v=c.value
                if v is None:continue
                if isinstance(v,datetime):
                    if v.time()!=datetime.min.time() or k not in ('start','end','filed'):
                        raise ValueError(f'Unexpected date-time in row {i}')
                    v=v.date().isoformat()
                elif isinstance(v,date):
                    if k not in ('start','end','filed'):raise ValueError(f'Unexpected date in row {i}')
                    v=v.isoformat()
                elif not isinstance(v,str):
                    if k not in numeric_fields or not isinstance(v,(int,float)):
                        raise ValueError(f'Use text for provenance fields in row {i}')
                result[k]=str(v)
            yield result
    finally:
        book.close()
