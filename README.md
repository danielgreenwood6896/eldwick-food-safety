# HACCP Kitchen Log – paperless food safety records

A free, open-source app that replaces the paper food safety diary in restaurants, cafés and takeaways.
It runs in the browser on a kitchen tablet or phone, works **offline**, needs **no account and no server**,
and prints an inspection-ready report whenever an inspector asks.

**[Open the app](https://dawsfer.github.io/haccp-kitchen-log/)** · **[Try it with demo data](https://dawsfer.github.io/haccp-kitchen-log/?demo)**

![Today screen](images/today.png)

## Why
Paper HACCP records get lost, filled in at the end of the week, or written in by "pencil-whipping" after the fact.
Inspectors see it all the time. This app makes the right thing the easy thing:

- **A daily checklist** shows what is due now: each fridge and freezer twice a day, opening and closing checks,
  cleaning tasks (daily / weekly / monthly) and the monthly probe calibration.
- **Automatic pass / fail** against critical limits as you type. A failed check **cannot be saved without a
  corrective action**.
- **Every record is time-stamped and signed** by the staff member recording it.
- **No secret edits.** Records can't be edited or deleted. A mistake is *voided* with a reason and who voided it,
  and stays visible in the history and the report.
- **Inspection report** for any period: summary, failed checks and corrective actions, every record, training,
  approved suppliers, allergen matrix and the limits used. Print it or save as PDF.

## What you can record
| Area | Records |
|---|---|
| Temperatures | Fridge / freezer checks |
| Goods in | Delivery checks (temperature, packaging, dates, accept / reject) |
| Cooking | Core temperature, cooling (time + temperature), reheating, hot holding |
| Daily checks | Opening checklist, closing checklist, cleaning sign-off |
| Equipment | Probe calibration (iced / boiling water), pest and maintenance issues |
| Staff | Training records |
| Allergens | Matrix of dishes × the 14 EU-regulated allergens, printable for staff and customers |

Default limits: fridge ≤ 5 °C, freezer ≤ −18 °C, cooking ≥ 75 °C, reheating ≥ 70 °C, hot holding ≥ 63 °C,
cooling to ≤ 5 °C within 120 minutes. **All limits are editable** in Setup. Confirm them with your local authority
and your own food safety management system.

## Use it in your kitchen
1. Open the app on the kitchen tablet or phone and choose **Add to Home Screen / Install**. It then works offline.
2. In **Setup**, enter the business name, staff, fridges and freezers, suppliers, cleaning tasks and checklists.
3. Staff choose their name at the top and record checks as they go.
4. Go to **Report → Backup** at least weekly and keep the file safe. Data is stored only on that device.

| Report | Allergen matrix | Phone |
|---|---|---|
| ![Report](images/report.png) | ![Allergens](images/allergens.png) | ![Mobile](images/mobile.png) |

## Privacy
All data stays in the browser's storage on your device (IndexedDB). Nothing is sent to any server. That also means
**you are responsible for backups**: clearing browser data or losing the device loses unbacked-up records.

## Tech
Plain HTML, CSS and JavaScript modules: no framework, no build step, no dependencies. Progressive Web App with a
service worker for offline use. Record types are defined in one schema ([`js/config.js`](js/config.js)), and the
forms, checks, history, CSV export and report are all generated from it, so adding a new record type takes a
few lines.

Run locally: `python -m http.server` in this folder, then open http://localhost:8000.

## Roadmap ideas
- Sync between several devices (optional, self-hosted)
- Bluetooth probe thermometers
- Reminders / notifications for overdue checks
- Multi-language (Irish, Polish, Portuguese and Spanish kitchens)

## Disclaimer
This tool helps you keep records; it does not replace a food safety management system based on HACCP principles,
staff training or advice from your local food safety authority.

## About
Built by a former public health inspector with 8+ years in food safety and QA, who has read too many
half-filled paper temperature logs.

MIT licence.
