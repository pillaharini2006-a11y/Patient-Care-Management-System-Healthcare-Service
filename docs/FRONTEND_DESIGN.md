# Streamlit Frontend — Design Specification

**Scope:** UI/UX and component design only (layout, navigation, reusable components, theming, page hierarchy). No code.
**Extends:** [`ARCHITECTURE.md`](ARCHITECTURE.md) §3 (Frontend Architecture) — this document is the detailed design the target `frontend/` tree in §1 is built against.
**Current state:** all 22 modules are complete; `frontend/app.py` uses `st.navigation`/`st.Page` with a **grouped** per-role page dict (adopted in Module 9, every group now populated) and a sidebar identity header (`components/sidebar.py`) with a live unread-notification badge (Module 17). Each role's dashboard (Module 20) calls one unified `GET /dashboard/summary` endpoint rather than the several separate calls each page made in earlier modules — see `docs/ARCHITECTURE.md`'s module summary and `pages/{admin,doctor,patient}.py`'s `dashboard()` functions. This spec was the full target design, built incrementally per the workflow note below rather than all at once; it now describes the delivered frontend, not a future one.

**Build workflow (revised after Module 8):** originally this design was to be built in full at a dedicated "Module 21 — Streamlit frontend shell" step, after every backend module was done. That was changed starting at Module 9: **every backend module now ships its own frontend pages in the same module**, so the app is usable end-to-end after each module rather than only at the very end. Consequences for how this document is applied:

- A role's navigation (§6) only lists pages backed by an already-built backend module — never a page calling an endpoint that doesn't exist yet. `frontend/app.py`'s `build_pages_for_role` carries inline comments marking exactly which future module adds which group/page next, so extending it is a one-line addition, not a redesign.
- Cross-cutting infrastructure this spec describes (full light/dark theming in §4, the notification bell in §3, Plotly charts in §5.7, calendar/timeline components in §5.8–5.9) is added when the module that first needs it is built (Notifications → Module 17, Analytics → Module 16, Appointment calendar → Module 11), not built ahead of time as inert scaffolding. The reusable component library (§5) grows the same way — `components/cards.py`'s `stat_card` is the only component built so far, added because Module 9's dashboards needed it.
- The sidebar identity header (§3, avatar + name + role badge) and grouped navigation (§2) were adopted immediately in Module 9 since both are cheap, apply uniformly to every role, and don't require data from an unbuilt module.

---

## 1. Design Principles

| Principle | What it means here |
|---|---|
| **Clinical clarity over decoration** | Every screen leads with the number/status a role needs first (today's appointment count, a patient's latest vitals, pending confirmations). Decoration never competes with data. |
| **One design language across three roles** | Admin, Doctor, and Patient see the same components (cards, tables, charts, timeline) with different data and a different navigation set — never three different visual systems. Consistency is what makes the app feel "professional," not novelty. |
| **Status is never color-alone** | Appointment/record/user status always pairs an icon or label with its color (confirmed/pending/cancelled, active/resolved/chronic) — required for accessibility and because color perception varies (see §4). |
| **Read-first, write-deliberate** | List/search/filter screens are dense and fast; anything that writes data (booking, prescribing, diagnosing) is a form with an explicit confirm step and inline validation — never an implicit action from a table row click. |
| **The chatbot is a peer surface, not a widget bolted on** | The AI Assistant gets its own full page per role (already true in the prototype's `ask_assistant`), styled consistently with the rest of the app rather than as a generic chat demo. |

---

## 2. Application Shell & Multipage Architecture

- **Entry point** (`frontend/app.py`): unchanged pattern — `st.set_page_config(layout="wide")` (upgraded from the prototype's `"centered"`, since dashboards, tables, and calendars need horizontal room), gate on `st.session_state["token"]`, render `login.py` if absent.
- **Navigation** built with `st.navigation(...)` using a **grouped dict**, not a flat list — Streamlit renders each dict key as a labeled section header in the sidebar, which is how the requested page groups (Dashboard / Calendar / Records / Analytics / Reports / Assistant) become visually distinct without any custom code. One `build_pages_for_role(role)` function per role still returns the grouped structure, keeping the existing single-source-of-truth pattern in `app.py`.
- **Page identity vs. URL**: each `st.Page` keeps a stable, human-readable title and icon (already the prototype's convention — 📊 dashboard, 📅 calendar, 📁 records) so the sidebar reads like a product, not a file listing.
- **State boundaries**: session state is namespaced by concern — `auth.*` (token, role, user_id), `theme.*` (§4), `chat.*` (per-role conversation buffer), `filters.*` (per-page filter/pagination state) — so switching pages never leaks one page's filter state into another's widgets.

---

## 3. Sidebar & Navigation Design

The sidebar has three fixed zones, top to bottom, present on every page:

1. **Identity header** — avatar initials in a colored circle (color derived from role: admin/doctor/patient each get a fixed accent, not random), full name, role badge, hospital/branch name if set. Replaces the prototype's plain `st.sidebar.markdown` line.
2. **Grouped navigation** — the `st.navigation` sections from §2, role-scoped. The active page is visually indicated by Streamlit's built-in selected-page styling; no custom active-state logic needed.
3. **Utility footer** — pinned at the bottom via `st.sidebar` ordering: theme toggle (§4), a notification bell with an unread-count badge (reads the `notifications` table via the same tool/service the chatbot uses — see `CHATBOT_TOOLS.md`), and the log-out button (existing behavior in `sidebar.py`, kept as-is: clear session keys, `st.rerun()`).

**Collapse behavior**: on narrow viewports the sidebar collapses to Streamlit's native hamburger-triggered overlay (built-in behavior, no extra work) — the identity header and utility footer collapse with it, so mobile users reach navigation through the same single control rather than a redesigned mobile nav.

---

## 4. Theming: Light Mode, Dark Mode, Professional Healthcare Palette

### 4.1 Palette

Built from the validated, colorblind-safe palette in the project's data-viz standard (`references/palette.md`) rather than an invented one — every hex below already passes the CVD/contrast validator, so no separate accessibility pass is needed for chart or status colors.

| Role | Light | Dark | Used for |
|---|---|---|---|
| Brand primary (categorical slot 1, blue) | `#2a78d6` | `#3987e5` | Primary buttons, active nav item, links, sequential chart hue |
| Page plane | `#f9f9f7` | `#0d0d0d` | App background |
| Surface (cards, tables, chart panels) | `#fcfcfb` | `#1a1a19` | Every card/table/chart container |
| Primary ink | `#0b0b0b` | `#ffffff` | Headings, primary text |
| Secondary ink | `#52514e` | `#c3c2b7` | Body text, labels |
| Muted ink | `#898781` | `#898781` | Timestamps, helper text, axis labels |
| Hairline border | `rgba(11,11,11,.10)` | `rgba(255,255,255,.10)` | Card borders, table row dividers |
| Status — good | `#0ca30c` | `#0ca30c` | Confirmed / completed / resolved / active-normal vitals |
| Status — warning | `#fab219` | `#fab219` | Pending confirmation / follow-up due / out-of-range vital |
| Status — serious | `#ec835a` | `#ec835a` | No-show / overdue |
| Status — critical | `#d03b3b` | `#d03b3b` | Cancelled / abnormal vital flag / emergency banner |

Category identity beyond status (e.g. distinguishing doctors on a shared calendar, or metrics on a multi-line vitals chart) draws from the fixed 8-hue categorical order in the same reference, always in that fixed order — never reassigned per filter state, so a doctor's color on the calendar doesn't shift when another doctor is filtered out (see the "color follows the entity" rule this repo's data-viz standard enforces).

**Why blue-led rather than the more common medical teal/green**: blue is the palette's validated slot 1 (best CVD separation as an opener) and reads as clinical/trustworthy without leaning on the literal "green = health" cliché every hospital app uses — status meaning (good/warning/etc.) already carries green where it actually means something (a normal vital, a confirmed visit), so it isn't diluted by also being the brand color.

### 4.2 Light/Dark Implementation

- **`.streamlit/config.toml`** sets the default `[theme]` block to the light-mode values above — this is what Streamlit's *native* widgets (buttons, inputs, `st.dataframe`) render with automatically, no extra work.
- **Custom surfaces** (cards, medical-record tiles, timeline, chatbot bubbles — anything built as styled HTML rather than a native widget) read the same palette as CSS custom properties scoped under a wrapper, following the exact light/dark declaration pattern in the project's data-viz standard: a `prefers-color-scheme: dark` media query covers users who haven't chosen, and a `data-theme="dark"`/`data-theme="light"` attribute on the root overrides it — that attribute is what the in-app toggle controls.
- **The toggle itself**: a sun/moon control in the sidebar footer (§3) writes `theme.mode` (`light`/`dark`/`system`) to session state; a small startup step stamps that value onto the page root's `data-theme` attribute so every custom component (cards, charts, chat bubbles) repaints consistently with Streamlit's own native-widget theme. Keeping native widgets and custom HTML on the *same* hex values (rather than independent palettes) is what prevents the "half the page is dark, half is still light" seam that ad hoc Streamlit theming usually produces.
- **Charts inherit the toggle**: every Plotly figure is built with `template="plotly_white"` (light) or `template="plotly_dark"` (dark) selected from `theme.mode`, and its explicit series colors come from the same palette table above — never Plotly's default qualitative palette, which isn't colorblind-validated.

### 4.3 Typography & Spacing

- System sans throughout (`system-ui, -apple-system, "Segoe UI", sans-serif`) — no display/serif face, per the data-viz standard's figure guidance; keeps large stat numbers and body text visually part of one system.
- Tabular figures (`font-variant-numeric: tabular-nums`) on anything columnar or comparable at a glance: table cells, vitals values, appointment times — proportional figures everywhere else (headings, prose).
- A single 8px spacing scale (8/16/24/32) drives card padding, column gaps, and section spacing so density is consistent between a tight admin table and a spacious patient dashboard card grid.

---

## 5. Reusable Component Library

Each component is a single function in `frontend/components/`, parameterized, used identically across all three roles with different data — this is what keeps 30+ pages visually coherent without 30+ bespoke layouts.

### 5.1 Cards

| Component | Purpose | Key states |
|---|---|---|
| **Stat card** | A single KPI (e.g. "Total Patients: 1,204", "Today's Appointments: 12") with an optional delta vs. previous period. Used on every dashboard's top row. | loading (skeleton), zero-state ("no data yet"), positive/negative delta coloring (status palette, never bare red/green without a ↑/↓ glyph) |
| **Doctor card** | Photo-initial avatar, name, specialization, fee, "Book" action. Used in directory/search results. | available today (status-good dot) vs. no near-term slots (muted dot) |
| **Appointment card** | Doctor/patient name, date/time, status badge, reason, contextual action (cancel/confirm/complete depending on role). | pending / confirmed / completed / cancelled / follow-up (badge + icon per §4.1) |
| **Medical record card** ("medical card") | One clinical encounter: date, visit reason, diagnosis chip(s), prescription summary, attached report icon if present, "View full record" expander. | has-attachment vs. text-only; multiple diagnoses shown as stacked chips, not a wall of text |
| **Notification card** | Compact row: icon, message, relative timestamp, read/unread dot. Used in the sidebar bell dropdown and a dedicated notifications page. | unread (bold + dot) vs. read (muted) |

All cards share one shell: a bordered, rounded surface-colored container (`st.container(border=True)` today; visually equivalent to the surface/border tokens in §4.1), consistent internal padding from the 8px scale, and a status accent as a **left border stripe**, not a full-card background wash — keeps dense card grids calm.

### 5.2 Tables

- **Data table wrapper** — a single component wrapping `st.dataframe` (read-only, sortable via built-in column-header sort, selectable rows for bulk actions) used everywhere a role browses many rows: admin's patient/doctor lists, a doctor's patient roster, an admin's cross-hospital appointment search.
- Configurable per call: which columns are visible, a status column rendered as a colored badge (not raw enum text), row click → navigates to the relevant detail view (patient detail, appointment detail) rather than editing inline.
- **Empty/loading/error states are part of the wrapper's contract**, not left to each page to reimplement: a skeleton row set while fetching, a centered "no results — try adjusting filters" message tied visually to the search/filter bar above it, and the shared error-banner pattern from `ARCHITECTURE.md` §10 on request failure.

### 5.3 Forms

- **One pattern for every write action**: `st.form(...)` with fields grouped by relatedness (e.g. booking = doctor + date/time + reason as one visual block), inline field-level validation messages sourced from the same Pydantic error shape the API returns, and a single primary submit button — never multiple ambiguous buttons in one form.
- **Confirmation step for clinically significant writes** (prescribe, diagnose, log surgery, cancel an appointment): submitting the form renders a read-only summary of what will be saved with a distinct "Confirm" action, rather than writing immediately on first submit — mirrors the write-tool confirmation rule already defined for the chatbot in `CHATBOT_TOOLS.md` §1, so the two entry points (form UI, chat) feel governed by the same rule instead of the chat being "safer" than the UI.
- **Multi-item forms** (a prescription's medicine list, a diagnosis with multiple codes) use a repeatable row pattern — `st.data_editor` for add/remove-row editing of the `prescription_items` list — instead of a fixed number of static fields.

### 5.4 Search

- A single search bar component: text input with a placeholder specific to context ("Search doctors by name or specialty," "Search patients by name"), debounced-feeling via `st.form` submit-on-enter (avoids re-querying on every keystroke), and a small "×" clear affordance once a query is active.
- Search and filters (5.5) always render in one row directly above the result table/card grid — matches the interaction convention already established for charts in this project's data-viz standard, applied consistently to non-chart list views too.

### 5.5 Filters

- **Filter bar**: a horizontal row of `st.selectbox`/`st.multiselect`/date-range controls, context-dependent (status filter + date range on appointment lists; specialty + availability on doctor search; entity type + date range on admin audit logs).
- **Active filter chips**: selected filters echo as small dismissable chips beneath the bar so a user always sees what's currently narrowing the list without re-opening each control — important on data-dense admin pages with 3–4 simultaneous filters.
- Filters persist per-page in `filters.<page_name>` session state so navigating away and back doesn't silently reset a deliberately narrowed view.

### 5.6 Pagination

- A shared pagination footer under every table/card grid: page indicator ("Page 2 of 14"), previous/next controls, and a page-size selector (10/25/50) — one component, reused by every list tool in `CHATBOT_TOOLS.md` §1's "Pagination" convention, so the REST-backed UI and the chatbot's own paginated replies stay consistent in default page size.
- Server-side pagination throughout (the component passes `page`/`page_size` to the API call) — never fetch-all-then-slice client-side, which would defeat the API's own pagination envelope (`ARCHITECTURE.md` §4).

### 5.7 Plotly Charts

All charts follow this project's data-viz standard in full (form choice → color-by-job → validated palette → mark spec → hover layer → accessibility pass) — summarized here for how they're packaged as reusable Streamlit components:

| Component | Chart form | Where used |
|---|---|---|
| **Trend line** | Single- or multi-line, sequential/categorical color per §4.1 | Health trends (vitals over time), admin analytics (appointment volume over time) |
| **Comparison bars** | Horizontal bar, one hue, sorted by value | Doctor statistics ranking, top-diagnoses list |
| **Distribution donut/bar** | Categorical, fixed hue order, ≤4 direct-labeled slices/bars, rest folded to "Other" | Patient demographics breakdown (gender/blood group/age group) |
| **Status mix** | Stacked bar using status palette only (never categorical hues) | Appointment status breakdown (confirmed/pending/cancelled/completed) over a period |
| **Stat tile** | No plot — hero number + small delta | Every dashboard's headline KPIs (§5.1's stat card is this component's card shell) |

Every chart ships with: a crosshair+tooltip (line/area) or per-mark hover (bar), a legend for ≥2 series, a "view as table" fallback toggle for accessibility, and dark-mode figures selected from `theme.mode` rather than a fixed template — no chart is exempt from the validator step in the data-viz standard before it ships.

### 5.8 Health Graphs

A specialization of the trend-line chart (5.7) for `health_metrics`: one chart per vital (blood pressure, heart rate, weight, SpO2, glucose), each with a **reference band** (shaded normal range behind the line, using the muted gridline token, not a bright color) so a patient or doctor sees at a glance whether a point falls outside expected range — the out-of-range points themselves render in the status-warning/critical hue with a small marker, never inferred as a diagnosis, just a visual flag per `CHATBOT_TOOLS.md`'s "flag, don't diagnose" rule. A compact multi-vital sparkline row (one thin sparkline per metric, no axes) appears on the patient dashboard and the doctor's patient-detail page; the full interactive version with the reference band lives on the dedicated Health Trends page.

### 5.9 Timeline

- A vertical timeline component for the patient's full clinical history and the admin's audit trail: each entry is a dot on a spine (colored by entry type — appointment/diagnosis/prescription/surgery/report, using the fixed categorical order) with date, a one-line summary, and an expand-to-detail affordance that reveals the relevant medical card (5.1) inline rather than navigating away.
- Chronological, newest-first by default, filterable by entry type using the shared filter bar (5.5) — this is the primary consumer of the `appointment_history`/`patient_history` data shapes already defined in `CHATBOT_TOOLS.md`.

### 5.10 Chatbot Page Component

- A `st.chat_message`/`st.chat_input` shell (already the prototype's pattern in `ask_assistant`), extended with: a persistent disclaimer strip ("not a substitute for medical advice," pinned above the input, not just a one-time message), suggested-prompt chips above an empty conversation (role-specific — a patient sees "Show my upcoming appointments," a doctor sees "What's on my schedule today"), and tool-result-aware rendering — when a reply is grounded in structured data (an appointment list, a chart-worthy vitals series), the assistant renders the same card/table/chart components from this section inline in the chat thread instead of flattening everything to prose, so "show my health trends" in chat renders the actual Health Graph component, not a text description of it.
- Streaming text rendering (token-by-token) per `AI_ASSISTANT_ARCHITECTURE.md` §20, with a typing indicator while a tool call is in flight, distinct from the token-streaming indicator, so a slow database-backed tool call doesn't read as a stalled model.

---

## 6. Complete Page Hierarchy

```mermaid
flowchart TD
    ROOT["app.py — shell"] --> AUTH

    subgraph AUTH["Unauthenticated"]
        L1["Login"]
    end

    ROOT --> ADMIN
    ROOT --> DOCTOR
    ROOT --> PATIENT

    subgraph ADMIN["Admin Navigation"]
        direction TB
        A0["§ Overview"]
        A1["Dashboard — clinic_overview stat cards + today snapshot"]
        A2["Analytics — appointment volume, no-show rate, fee trends"]

        B0["§ People"]
        B1["Doctors — search · filter by specialty/hospital · paginated table · doctor detail"]
        B2["Patients — search · filter · paginated table · patient detail (aggregate stats only)"]
        B3["Doctor Statistics — ranked performance table + per-doctor scorecard"]
        B4["Patient Statistics — demographic/utilization charts, aggregate only"]

        C0["§ Operations"]
        C1["Appointment Calendar — all-hospital calendar view, filter by doctor/status"]
        C2["Appointments — searchable/paginated list (list-view alt. to calendar)"]
        C3["Reports — generate/export analytics & statistics as CSV/PDF"]

        D0["§ Compliance"]
        D1["Audit Logs — PHI access/mutation trail, filtered query"]
        D2["System Activity — login/session activity feed"]

        E0["§ Assistant"]
        E1["AI Chatbot — admin-scoped tool catalog"]

        F0["§ Account"]
        F1["My Profile"]
        F2["Settings — theme toggle, notification preferences"]
    end

    subgraph DOCTOR["Doctor Navigation"]
        direction TB
        G0["§ Today"]
        G1["Dashboard — today's agenda, pending confirmations, quick stats"]

        H0["§ Schedule"]
        H1["Appointment Calendar — day/week/month view toggle (merges today/weekly/monthly)"]
        H2["Manage Availability — weekly slot editor"]

        I0["§ Patients"]
        I1["My Patients — search own roster, paginated table"]
        I2["Patient Detail — tabs: History (timeline) · Vitals (health graphs) · Reports · Surgeries"]

        J0["§ Clinical"]
        J1["Medical Records — create encounter record (diagnosis + prescription + notes)"]
        J2["Prescriptions — issue/view, per patient"]
        J3["Diagnoses — record/view, per patient"]
        J4["Surgeries — log/view, per patient"]
        J5["Follow-ups — schedule, linked to a parent appointment"]

        K0["§ Assistant"]
        K1["AI Chatbot — doctor-scoped tool catalog"]

        M0["§ Account"]
        M1["My Profile"]
        M2["Settings"]
    end

    subgraph PATIENT["Patient Navigation"]
        direction TB
        N0["§ Home"]
        N1["Dashboard — health summary card, next appointment, quick actions"]

        O0["§ Care"]
        O1["Find a Doctor — list · search · specialty filter"]
        O2["Book Appointment"]
        O3["Appointment Calendar — my appointments, calendar/list toggle"]
        O4["Appointment History — full timeline incl. cancelled"]

        P0["§ My Health"]
        P1["Medical Records — encounter timeline + medical cards"]
        P2["Health Trends — per-vital graphs with reference bands"]
        P3["Prescriptions — current & past, with medicine detail"]
        P4["Reports — lab/radiology/pathology, download links"]
        P5["Surgery History"]

        Q0["§ Assistant"]
        Q1["AI Chatbot — patient-scoped tool catalog"]

        R0["§ Account"]
        R1["My Profile"]
        R2["Settings"]
    end
```

Notes on the tree:

- **"Appointment Calendar," "Medical Records," "Analytics," and "Reports"** — the four cross-cutting sections named in the request — appear under every role, but never as the same page: each is role-scoped both in data (via the ownership rules already defined in `CHATBOT_TOOLS.md`/`AI_ASSISTANT_ARCHITECTURE.md` §5–6) and in which sub-views exist (an admin's Calendar spans the hospital; a doctor's spans their own schedule with an availability editor; a patient's is their own bookings only). "Analytics"/"Reports" are admin-only in this tree since they're aggregate/operational by nature — a doctor's closest equivalent is their own `Monthly Appointments` volume view, already covered as a Schedule sub-view, not a separate analytics surface.
- **Doctor's `today_appointments`/`weekly_appointments`/`monthly_appointments`** (three separate tools in `CHATBOT_TOOLS.md`) collapse into **one Appointment Calendar page with a view-mode toggle** in the UI — three chat tools map to one page with a segmented control, which is the more natural UI shape than three separate pages a doctor would have to navigate between.
- **Patient Detail (doctor view)** and **Medical Records (patient view)** intentionally reuse the same Timeline + Medical Card components (§5.9, §5.1) — same visual language, different data scope and available actions (doctor gets write actions inline; patient gets read + download only).

---

## 7. Responsive Layout Strategy

- **Wide layout, fluid columns**: `layout="wide"` at the shell level; every page composes its content from `st.columns(...)` with *ratio*, not fixed pixel widths (e.g. a dashboard's stat-card row uses four equal columns that Streamlit automatically re-flows narrower on smaller viewports rather than a hand-built breakpoint system).
- **Three effective breakpoints**, handled by Streamlit's own column-wrapping behavior plus deliberate column-count choices per width class rather than custom media queries:
  - **Desktop (≥1200px)**: full multi-column dashboards (e.g. 4-across stat cards, calendar + side detail panel).
  - **Tablet (~768–1200px)**: components that specify 3–4 columns are authored to also make sense at 2 columns — stat card rows and chart grids are built in pairs so Streamlit's natural reflow at this width still lines up cleanly.
  - **Mobile (<768px)**: sidebar collapses to the hamburger overlay (§3); multi-column card grids and side-by-side chart layouts fall back to a single stacked column — the design rule is every component must render sensibly at `st.columns(1)`, since that's the true floor Streamlit gives you on a phone.
- **Tables on narrow viewports**: the data table wrapper (§5.2) switches its column set to a reduced "priority columns only" configuration below a width threshold (e.g. drop secondary columns like "created by," keep name/status/date) rather than forcing horizontal scroll, which is a poor mobile pattern for a clinical list.
- **Charts**: Plotly figures are always rendered with `use_container_width=True` and no fixed pixel width, so they inherit the same fluid column behavior as everything else — the only fixed dimension is chart *height*, tuned per chart type so it stays legible when the column narrows.

---

## 8. Cross-Reference: Design ↔ Data & Chatbot Contracts

This design intentionally reuses shapes already defined elsewhere rather than inventing parallel ones:

- Every list/table page's columns map 1:1 to a tool's `Outputs` fields in `CHATBOT_TOOLS.md` (e.g. the Doctors table's columns are exactly `list_doctors`'s output shape) — so the same data, however it's fetched (REST call from a page, or a chat reply rendering the table component per §5.10), looks identical to the user.
- Every card's status badge vocabulary matches the DB enum values in `DATABASE_DESIGN.md` §6 (`appointment_status`, `diagnosis_status`, etc.) — the UI never invents a status the schema doesn't have.
- Write forms' confirmation-before-submit pattern (§5.3) and the chatbot's confirm-before-write rule (`CHATBOT_TOOLS.md` §1, `AI_ASSISTANT_ARCHITECTURE.md` §12) are the same rule expressed in two surfaces — a user should never find the chat assistant more (or less) cautious about a booking than the form is.
