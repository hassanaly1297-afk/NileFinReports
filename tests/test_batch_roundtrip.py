from nilefinreports import batch
from openpyxl import load_workbook
import pytest


def test_batch_export_reimport_850_cases(tmp_path):
    data=[]
    for company in range(85):
        for year in range(2021,2026):
            for scope in ('standalone','consolidated'):
                row={key:'' for key in batch.FIELDS}
                row.update(ticker=f'T{company:03}',year=str(year),statement_type=scope,
                           currency='EGP',unit='thousands',source_note='=not a formula',
                           assets=str(100+company),liabilities='60',equity=str(40+company),
                           revenue='100',net_income='-10')
                data.append(row)
    original=batch.calculate(data)
    p=tmp_path/'batch.xlsx';p.write_bytes(batch.workbook(original))
    assert batch.from_file(p,trusted=True)==original
    wb=load_workbook(p)
    assert wb['Financial Data'].max_row==851
    assert wb['Financial Data']['F2'].data_type=='s'
    assert wb['Missing Data'].max_row>850
    # A changed calculated result must not alter the reimported raw data.
    wb['Financial Ratios'].cell(2,len(batch.FIELDS)+1,'9999')
    wb.save(p);wb.close()
    assert batch.from_file(p,trusted=True)==original
    with pytest.raises(ValueError,match='trusted'): batch.from_file(p)
