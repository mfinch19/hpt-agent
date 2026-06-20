---
name: fetch-medicare
description: "Pulls actual CMS Medicare payments and discharge volume per hospital per DRG. Use for the verification column and for volume ranking."
---

Queries the CMS Medicare Inpatient Hospitals by Provider & Service dataset
(data.cms.gov, CY2024, dataset ID 690ddc6c-2767-4618-b277-420ffb2bf27c).

Input: list of CMS provider IDs + DRG code.
Output: {provider_id: {hospital_name, city, avg_medicare_paid, avg_total_paid, avg_billed, discharge_count}}

Run standalone:
  python skills/fetch-medicare/fetch_medicare.py --metro chicago --drg 470
  python skills/fetch-medicare/fetch_medicare.py --providers 140010,140119 --drg 470
