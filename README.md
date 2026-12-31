# Pixtron

Custom Frappe v16 / ERPNext v16 application for **Pixtron Televisions** (SKD smart TV manufacturing, dealer distribution, warranty tracking, installation management, and after-sales service).

```text
Supplier → Pixtron Manufacturing → Dealer → Customer → Installation → Warranty → After-Sales Service
```

---

## Core Custom DocTypes

Located under `pixtron/pixtron/doctype/`:

| DocType | Purpose |
| :--- | :--- |
| **Installation Request** | Customers submit installation requests via Web Form; validated to prevent duplicate active/completed requests for the same serial number (`Rejected`/`Cancelled` allow re-request). |
| **Installation Team** | Master list of installation technicians and mobile numbers. |
| **Installation Completion** | Technicians record completion timestamp, remarks, and customer feedback rating. |
| **Warranty register** | Tracks end-customer warranty registration with purchase date, serial number, and email; prevents duplicate registrations and expired-warranty re-registration. |
| **Dealer Sales Registration** | Submittable DocType (`DSR-.YYYY.-.#####`) recording dealer-to-customer retail sales without creating ERPNext Sales Invoices, Stock Entries, Delivery Notes, or GL entries. |
| **Dealer Sales Report** / **Dealer Sales Item** | Dealer-wise sales report DocType and child table. |
| **Replacement Item** | Child table tracking replacement components on `Maintenance Visit`. |

### Additional Existing Customizations
- **Web Forms:** `pixtron/pixtron/web_form/` (`register-warranty`, `installation-request`)
- **Warranty Claim Client Script:** `pixtron/public/js/warranty.js` (auto-checks warranty status for a product)
- **Custom Mixin & APIs:** `pixtron/api.py` (`validate_serial_no`, `find`, `remainder`, `WarrantyClaimMixin`)

---

## Self-Service Portals (`/pixtron-portal`)

All portals use standard Frappe Website User authentication, strict server-side ownership/role validation, `no_cache = 1`, and zero `allow_guest=True` endpoints.

### Roles & Routing

Configured automatically on `after_migrate` via `pixtron/portal/setup.py`:

| Role | `desk_access` | `home_page` | Access |
| :--- | :--- | :--- | :--- |
| **`End Customer`** | `0` | `/pixtron-portal` | Customer Portal (matched via `Serial No.custom_customer_email`) |
| **`Pixtron Dealer`** | `0` | `/pixtron-portal` | Dealer Portal (matched via `Customer.custom_is_dealer = 1` + `email_id` or linked `Contact`) |
| **`Pixtron Admin`** | `1` | `/pixtron-portal/admin-dashboard` | Admin Console + ERPNext Desk (`Administrator` and `System Manager` also have access) |

Dual-role users (`End Customer` + `Pixtron Dealer`) see a portal switcher at `/pixtron-portal?choose=1`.

---

### 1. Customer Portal (Cool Light Theme)

| Route | Description |
| :--- | :--- |
| `/pixtron-portal/customer-dashboard` | Summary KPIs, featured TV card with remaining-coverage bar, quick actions, and recent service activity |
| `/pixtron-portal/my-products` | Search, filter, sort, and paginate registered TVs (responsive 1 / 2 / 3 / 4+ layouts) |
| `/pixtron-portal/product-details?serial_no=...` | Full product info, warranty details, installation status, and service history |
| `/pixtron-portal/warranty-tracking` | Remaining warranty coverage bars, expiry dates, status badges, and conditional actions |
| `/pixtron-portal/service-requests` | Raise and track `Warranty Claim` service requests with optional photo attachment |

**Backend:** `pixtron/portal/customer.py` · `pixtron/portal/api.py`

---

### 2. Dealer Portal (Warm Light Theme)

| Route | Description |
| :--- | :--- |
| `/pixtron-portal/dealer-dashboard` | 6-KPI summary, monthly SVG sales chart, product-wise sales, recent sales, received stock, and pending warranties |
| `/pixtron-portal/dealer-inventory` | Serial-tracked inventory (`Available` / `Sold` / `Returned`) from submitted Delivery Notes, search, filters, CSV export, and details modal |
| `/pixtron-portal/dealer-register-sale` | 4-step wizard (`Select Product` → `Customer Details` → `Sales Details` → `Review & Confirm`) with private invoice upload and optional instant warranty registration |
| `/pixtron-portal/dealer-warranty` | Activate warranties for sold units reusing `Warranty register` |
| `/pixtron-portal/dealer-sales-history` | Filterable DSR & legacy warranty sales history, masked customer phone, private invoice download, and CSV export |
| `/pixtron-portal/dealer-performance` | Total/monthly sales, growth %, best-selling models, stock ageing buckets, and warranty completion rate |

**Backend:** `pixtron/portal/dealer.py` · `pixtron/portal/api.py`

---

### 3. Admin Console (Light / Dark Toggle)

| Route | Description |
| :--- | :--- |
| `/pixtron-portal/admin-dashboard` | 12 drill-down KPIs, global date/company/warehouse/model filters, revenue & mfg-vs-sales charts, top dealers, warranty/inventory splits, alerts |
| `/pixtron-portal/admin-notifications` | Live alert center across inventory, production, warranties, installations, maintenance, invoices, and system errors |
| `/pixtron-portal/admin-manufacturing` | Work Orders, Stock Entries, raw material consumption, Job Cards, BOMs, and Quality Inspections |
| `/pixtron-portal/admin-inventory` | Warehouse Bins & valuation separated from dealer-delivered serials, stock movements, and CSV export |
| `/pixtron-portal/admin-traceability` | Serial number lifecycle timeline (explicitly discloses unavailable component-to-TV batch mappings) |
| `/pixtron-portal/admin-dealers` | Dealer directory, metrics, detail modal, create dealer, and portal access toggle |
| `/pixtron-portal/admin-customers` | End-customer directory (excluding dealers) and linked TV/warranty/service history modal |
| `/pixtron-portal/admin-sales` | Strictly separated revenue buckets: (1) Pixtron→Dealer, (2) Pixtron Direct→Customer, (3) Dealer Retail (excluded from company revenue) |
| `/pixtron-portal/admin-suppliers` | PO / PR / PI analytics, SKD component categories, and recorded receipt rejection rates |
| `/pixtron-portal/admin-warranty` | Warranty registrations, expiry breakdown, pending DSR activations, and claim review |
| `/pixtron-portal/admin-installations` | Installation requests (list + chronological schedule view), approve/reject, assign technician, and reschedule |
| `/pixtron-portal/admin-services` | Warranty claims (status update), maintenance visits, replacement items, and material requests |
| `/pixtron-portal/admin-reports` | 12 report cards with permission-aware CSV exports and Desk report links |

**Backend:** `pixtron/portal/admin/` (`auth.py`, `api.py`, `dashboard.py`, `manufacturing.py`, `inventory.py`, `dealers.py`, `customers.py`, `sales.py`, `warranty.py`, `installations.py`, `services.py`, `traceability.py`, `suppliers.py`, `reports.py`, `notifications.py`)

---

## Folder Structure

```text
pixtron/
├── api.py                         # Legacy whitelisted APIs, warranty reminder, WarrantyClaimMixin
├── hooks.py                       # App hooks, role_home_page, get_website_user_home_page, after_migrate
├── portal/
│   ├── auth.py                    # Session identity, dealer/customer mapping, ownership guards
│   ├── customer.py                # Customer Portal logic & warranty calculations
│   ├── dealer.py                  # Dealer Portal inventory, sales, warranty & CSV exports
│   ├── api.py                     # Whitelisted Customer & Dealer Portal APIs
│   ├── setup.py                   # Idempotent role & home_page setup
│   └── admin/                     # Modular Admin Console backend & APIs
├── templates/includes/
│   ├── pixtron_portal/            # Shared Customer & Dealer shell + Jinja macros
│   └── pixtron_admin/             # Shared Admin Console shell (light/dark toggle, collapsible groups)
├── public/
│   ├── css/                       # pixtron_portal.css, pixtron_admin.css (Plus Jakarta Sans + JetBrains Mono)
│   ├── js/                        # pixtron_portal.js, pixtron_admin.js, warranty.js
│   └── images/                    # Pixtron logo assets & dark TV fallback image
├── www/pixtron-portal/            # Underscored .py controllers paired with hyphenated .html routes
└── pixtron/doctype/               # Custom Pixtron DocTypes
```

---

## Setup & Maintenance

```bash
# Apply schema changes (Dealer Sales Registration) and portal role setup
bench --site learning.localhost migrate

# Clear cached templates/assets after UI updates
bench --site learning.localhost clear-website-cache
```

### Assigning Portal Users
- **Customer:** Ensure `Serial No.custom_customer_email` matches the user's email (and optionally assign the `End Customer` role).
- **Dealer:** Assign **`Pixtron Dealer`** to the user and verify a `Customer` record exists with `custom_is_dealer = 1` and matching `email_id` (or linked `Contact`).
- **Admin:** Log in as **`Administrator`**, or assign **`Pixtron Admin`** to a `System User`.

---

## Known Data Notes
- Legacy `Warranty register` records created before `Dealer Sales Registration` are classified as `Sold` (`Legacy`) in the Dealer Portal; unknown historical selling prices are excluded from revenue totals.
- Batch `Manufacture` Stock Entries do not link individual component serials to finished TV serials, so Admin Traceability displays `Component mapping unavailable` instead of inferring mappings.
- `Dealer A`'s stored email currently contains a stray space (`rajkumar.cs23@ bitsathy.ac.in`), and `VisionX 43` uses serial prefix `VisonX 43-`; existing stored records were intentionally left untouched.
