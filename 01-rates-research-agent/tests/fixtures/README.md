# Test fixtures

Saved responses from the Bank of England database (IADB),
used so the tests never touch the network. The files are
unmodified: bytes exactly as received.

| File | Retrieved (UTC, approx.) | Request |
|---|---|---|
| boe_dec2026.xml | 2026-12-15 17:04 | Bank Rate and SONIA, 1 to 11 Dec 2026 |
| boe_empty_weekend.xml | 2026-12-15 17:08 | Bank Rate and SONIA, 5 to 6 Dec 2026 |

Source URLs:

- https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp?CodeVer=new&xml.x=yes&Datefrom=01/Dec/2026&Dateto=11/Dec/2026&SeriesCodes=IUDBEDR,IUDSOIA
- https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp?CodeVer=new&xml.x=yes&Datefrom=05/Dec/2026&Dateto=06/Dec/2026&SeriesCodes=IUDBEDR,IUDSOIA

## Licence and attribution

Contains public sector information licensed under the
Open Government Licence v3.0.
https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/

SONIA and/or SONIA Compounded Index data licensed under the
Open Government Licence v3.0 and copyright the Governor and
Company of the Bank of England. The trade marks “Bank of
England” and “SONIA” are registered trade marks of the Bank
of England.