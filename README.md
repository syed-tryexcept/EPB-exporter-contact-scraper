# EPB Exporter Contact Scraper

A Python script that collects business contact details of jute-sector exporters
listed on the EPB Exporter Database (edb.epb.gov.bd), filtered by HS codes 5301-5310.

## How it works
1. Exporter profile URLs are collected into `exporter_urls.csv`.
2. The script opens each profile and requests the "Business Contact" details.
3. The site protects contact details with a captcha. The captcha is solved
   **manually** by the user; the script does not bypass it.
4. A 90-second cooldown is kept between captcha submissions to avoid
   overloading the site.
5. Results are saved to `exporter_contacts.xlsx`.

## Requirements
- Python 3.x
- [list libraries here, e.g. requests, selenium, openpyxl]

## Usage
python epb_contact_scraper.py

## Notes
- Output data files are not included in this repository.
- Use responsibly and respect the website's terms of use.
- Contact data belongs to the respective exporters; do not misuse it.

## License
MIT