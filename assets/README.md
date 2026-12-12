# GradBridge design assets

Everything a developer needs besides the spec. Each file is named after the page and slot that uses it,
so you never have to guess. Full placement details (classes, alt text, object-position) are in the
**Image library** and in each page section of [`docs/design/GradBridge_UI_Design_Spec.md`](../docs/design/GradBridge_UI_Design_Spec.md).

On your machine this folder is `D:\CSE Courses\CSE 471\GradBridge-Study-Abroad\assets\`.

## Use in the Flask app

Nothing is copied. Flask serves this folder directly after one change in `gradbridge/__init__.py`:

```python
app = Flask(__name__, static_folder="../assets", static_url_path="/assets")
```

| Files | Reference in a template | URL |
|---|---|---|
| `images/<Folder>/<file>.jpg` | `url_for('static', filename='images/<Folder>/<file>.jpg')` | `/assets/images/<Folder>/<file>.jpg` |
| `brand/<file>.svg` | `url_for('static', filename='brand/<file>.svg')` | `/assets/brand/<file>.svg` |
| `images/source/` | not used by pages | originals, only for re-cropping |

Folders are named by module: `CommonWorkflow/` (Batch 2), `Module-1/` (Batch 3), `Module-2/` (Batch 4), `Module-3/` (Batch 5). File naming rule: `b<batch>-<page>-<slot>[-<country>].jpg`. Country versions: `usa`, `canada`, `australia`, `germany` (pick by the record's country, lower case).

## Brand (`brand/`)

| File | Use |
|---|---|
| [logo-color.svg](brand/logo-color.svg) | Navbar and auth pages on light backgrounds |
| [logo-reversed.svg](brand/logo-reversed.svg) | Steel sidebar, footer, dark panels |
| [logo-mark.svg](brand/logo-mark.svg) | Mark only: collapsed spaces, avatars of the system, emails |
| [favicon.svg](brand/favicon.svg) | `<link rel="icon">` in `base.html` |

## Batch 2 photos (`images/CommonWorkflow/`)

| File | Page | Slot | Shown at (CSS px) | File size (px) |
|---|---|---|---|---|
| [b2-landing-cta-band-background.jpg](images/CommonWorkflow/b2-landing-cta-band-background.jpg) | B2-P01 Landing | CTA band background (80% steel overlay) | full width × ~340 | 2400 × 570 |
| [b2-landing-destination-card-australia.jpg](images/CommonWorkflow/b2-landing-destination-card-australia.jpg) | B2-P01 Landing | Destinations, card 3 (Australia) top | card width × 200 | 640 × 450 |
| [b2-landing-destination-card-canada.jpg](images/CommonWorkflow/b2-landing-destination-card-canada.jpg) | B2-P01 Landing | Destinations, card 2 (Canada) top | card width × 200 | 640 × 450 |
| [b2-landing-destination-card-germany.jpg](images/CommonWorkflow/b2-landing-destination-card-germany.jpg) | B2-P01 Landing | Destinations, card 4 (Germany) top | card width × 200 | 640 × 450 |
| [b2-landing-destination-card-usa.jpg](images/CommonWorkflow/b2-landing-destination-card-usa.jpg) | B2-P01 Landing | Destinations, card 1 (USA) top | card width × 200 | 640 × 450 |
| [b2-landing-hero-arch-bottom-right-canada.jpg](images/CommonWorkflow/b2-landing-hero-arch-bottom-right-canada.jpg) | B2-P01 Landing | Hero collage, bottom-right inverted arch | 210 × 240 | 420 × 480 |
| [b2-landing-hero-arch-large-usa.jpg](images/CommonWorkflow/b2-landing-hero-arch-large-usa.jpg) | B2-P01 Landing | Hero collage, large left arch | 300 × 440 | 600 × 880 |
| [b2-landing-hero-arch-top-right-australia.jpg](images/CommonWorkflow/b2-landing-hero-arch-top-right-australia.jpg) | B2-P01 Landing | Hero collage, top-right arch | 230 × 290 | 460 × 580 |
| [b2-login-right-arch-panel.jpg](images/CommonWorkflow/b2-login-right-arch-panel.jpg) | B2-P03 Log in | Right arch panel | ~652 × 892 | 1304 × 1784 |

## Batch 3 photos (`images/Module-1/`)

| File | Page | Slot | Shown at (CSS px) | File size (px) |
|---|---|---|---|---|
| [b3-community-hub-banner-australia.jpg](images/Module-1/b3-community-hub-banner-australia.jpg) | B3-P17 Community hub feed | Hub banner (also its university subcommunities) | full width × 210 | 2240 × 400 |
| [b3-community-hub-banner-canada.jpg](images/Module-1/b3-community-hub-banner-canada.jpg) | B3-P17 Community hub feed | Hub banner (also its university subcommunities) | full width × 210 | 2240 × 400 |
| [b3-community-hub-banner-germany.jpg](images/Module-1/b3-community-hub-banner-germany.jpg) | B3-P17 Community hub feed | Hub banner (also its university subcommunities) | full width × 210 | 2240 × 400 |
| [b3-community-hub-banner-usa.jpg](images/Module-1/b3-community-hub-banner-usa.jpg) | B3-P17 Community hub feed | Hub banner (also its university subcommunities) | full width × 210 | 2240 × 400 |
| [b3-community-hub-card-australia.jpg](images/Module-1/b3-community-hub-card-australia.jpg) | B3-P16 Communities index | Hub card banner | ~546 × 160 | 1080 × 320 |
| [b3-community-hub-card-canada.jpg](images/Module-1/b3-community-hub-card-canada.jpg) | B3-P16 Communities index | Hub card banner | ~546 × 160 | 1080 × 320 |
| [b3-community-hub-card-germany.jpg](images/Module-1/b3-community-hub-card-germany.jpg) | B3-P16 Communities index | Hub card banner | ~546 × 160 | 1080 × 320 |
| [b3-community-hub-card-usa.jpg](images/Module-1/b3-community-hub-card-usa.jpg) | B3-P16 Communities index | Hub card banner | ~546 × 160 | 1080 × 320 |
| [b3-program-card-cover-australia.jpg](images/Module-1/b3-program-card-cover-australia.jpg) | B3-P07 Program directory · B3-P09 Saved programs | Program card cover (by country) · saved-row arch thumbnail | ~357 × 140 · 104 × 116 | 720 × 280 |
| [b3-program-card-cover-canada.jpg](images/Module-1/b3-program-card-cover-canada.jpg) | B3-P07 Program directory · B3-P09 Saved programs | Program card cover (by country) · saved-row arch thumbnail | ~357 × 140 · 104 × 116 | 720 × 280 |
| [b3-program-card-cover-germany.jpg](images/Module-1/b3-program-card-cover-germany.jpg) | B3-P07 Program directory · B3-P09 Saved programs | Program card cover (by country) · saved-row arch thumbnail | ~357 × 140 · 104 × 116 | 720 × 280 |
| [b3-program-card-cover-usa.jpg](images/Module-1/b3-program-card-cover-usa.jpg) | B3-P07 Program directory · B3-P09 Saved programs | Program card cover (by country) · saved-row arch thumbnail | ~357 × 140 · 104 × 116 | 720 × 280 |
| [b3-program-detail-hero-australia.jpg](images/Module-1/b3-program-detail-hero-australia.jpg) | B3-P08 Program detail | Hero banner (by country) | ~1112 × 260 | 2240 × 480 |
| [b3-program-detail-hero-canada.jpg](images/Module-1/b3-program-detail-hero-canada.jpg) | B3-P08 Program detail | Hero banner (by country) | ~1112 × 260 | 2240 × 480 |
| [b3-program-detail-hero-germany.jpg](images/Module-1/b3-program-detail-hero-germany.jpg) | B3-P08 Program detail | Hero banner (by country) | ~1112 × 260 | 2240 × 480 |
| [b3-program-detail-hero-usa.jpg](images/Module-1/b3-program-detail-hero-usa.jpg) | B3-P08 Program detail | Hero banner (by country) | ~1112 × 260 | 2240 × 480 |

## Batch 4 photos (`images/Module-2/`)

| File | Page | Slot | Shown at (CSS px) | File size (px) |
|---|---|---|---|---|
| [b4-budget-scenario-card-australia.jpg](images/Module-2/b4-budget-scenario-card-australia.jpg) | B4-P09 Budget planner | Scenario card top (by destination) · "add scenario" arch thumbnail | ~380 × 116 · 96 × 72 | 720 × 232 |
| [b4-budget-scenario-card-canada.jpg](images/Module-2/b4-budget-scenario-card-canada.jpg) | B4-P09 Budget planner | Scenario card top (by destination) | ~380 × 116 | 720 × 232 |
| [b4-budget-scenario-card-germany.jpg](images/Module-2/b4-budget-scenario-card-germany.jpg) | B4-P09 Budget planner | Scenario card top (by destination) | ~380 × 116 | 720 × 232 |
| [b4-budget-scenario-card-usa.jpg](images/Module-2/b4-budget-scenario-card-usa.jpg) | B4-P09 Budget planner | Scenario card top (by destination) | ~380 × 116 | 720 × 232 |
| [b4-mentor-booking-banner.jpg](images/Module-2/b4-mentor-booking-banner.jpg) | B4-P04 Find a mentor | Top banner (steel gradient over it) | full width × 180 | 2224 × 360 |

## Module 3 photos · Batch 5 (`images/Module-3/`)

| File | Page | Slot | Shown at (CSS px) | File size (px) |
|---|---|---|---|---|
| [b5-opportunity-cover-australia.jpg](images/Module-3/b5-opportunity-cover-australia.jpg) | B5-P13 Research board · B5-P14 Opportunity detail | Opening card cover (by country) · detail hero | ~380 × 120 · full width × 200 | 720 × 260 |
| [b5-opportunity-cover-canada.jpg](images/Module-3/b5-opportunity-cover-canada.jpg) | B5-P13 Research board · B5-P14 Opportunity detail | Opening card cover (by country) · detail hero | ~380 × 120 · full width × 200 | 720 × 260 |
| [b5-opportunity-cover-germany.jpg](images/Module-3/b5-opportunity-cover-germany.jpg) | B5-P13 Research board · B5-P14 Opportunity detail | Opening card cover (by country) · detail hero | ~380 × 120 · full width × 200 | 720 × 260 |
| [b5-opportunity-cover-usa.jpg](images/Module-3/b5-opportunity-cover-usa.jpg) | B5-P13 Research board · B5-P14 Opportunity detail | Opening card cover (by country) · detail hero | ~380 × 120 · full width × 200 | 720 × 260 |

## Originals (`images/source/`)

Cleaned 2400 px originals that every crop above was cut from. Credits: [images/CREDITS.md](images/CREDITS.md).

| File | Place |
|---|---|
| [source-australia-sydney.jpg](images/source/source-australia-sydney.jpg) | The University of Sydney, Australia |
| [source-canada-ubc.jpg](images/source/source-canada-ubc.jpg) | University of British Columbia, Canada (people cropped out) |
| [source-germany-hof.jpg](images/source/source-germany-hof.jpg) | Hof University, Germany (people cropped out) |
| [source-usa-richmond-aerial.jpg](images/source/source-usa-richmond-aerial.jpg) | University of Richmond, USA (aerial) |
| [source-usa-stanford.jpg](images/source/source-usa-stanford.jpg) | Stanford University, USA |

## Pages with no photo

All other pages use no photos: avatars are initials in arch frames, and decorations (flight paths, arches, stamps) are inline SVG written out in the spec. So Batch 3 pages P01–P06, P10–P15 and P18–P31, every Batch 4 page except P04 and P09, every Batch 5 page except P13 and P14, and all of Batch 6, need no image files.
