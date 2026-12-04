# Find help near me

HaqMera returns government-sourced worker-help offices in Punjab. The same read-only service serves the HTTP router,
the existing assistant agents, and a Gemini Live tool. It uses the district the worker selects, falls back to the
district saved with their consent, or ranks candidates by estimated driving distance after a separate location action.
The lookup makes zero model calls and makes no worker-account changes.

## Verified office coverage on 2026-12-01

The [offline registry](../backend/haqmera/legal/data/offices.json) stores the official English description, a localized
name and address, district, any officially published office phone, and source and retrieval date. The Urdu and
Shahmukhi names and addresses are localized renderings of the cited facts. Urdu, Roman Urdu, Shahmukhi and English
worker copy still needs native-speaker review. Verification establishes publication, so opening hours, counter access
and eligibility remain unknown.

| Registry coverage | What was verified |
| --- | --- |
| Rahim Yar Khan district labour office | The district government's Labour Authority page publishes its address near the College of Technology and an office number. [Official listing](https://rykhan.punjab.gov.pk/labour_authority) |
| Lahore Labour and HR Department Secretariat | The divisional government publishes the road and office phone. This is the provincial secretariat. [Lahore Division](https://lahoredivision.punjab.gov.pk/provincial) |
| Lahore Punjab workplace harassment Ombudsperson | National Assembly correspondence and the Women Development Department referral directory agree on the Garden Town address. The Punjab Police page lists an older address and a different phone, so the result omits the phone. [National Assembly, p. 2](https://www.na.gov.pk/uploads/documents/68f0dfd04dfd2_436.pdf#page=2), [WDD directory, p. 19](https://wdd.punjab.gov.pk/system/files/Referral%20Directory%20Punjab_UNTF_1.pdf#page=19), [Punjab Police reference](https://punjabpolice.gov.pk/Women_Ombudsperson_Punjab) |
| Federal harassment offices in Lahore and Multan | FOSPAH publishes both physical offices and their phone numbers. The office category identifies the service. [FOSPAH contact page](https://www.fospah.gov.pk/Detail/Zjk0OGQ2NTgtZGVlZi00NmFiLWFiNzgtNDg5YThkOTQ0OWU0) |
| Lahore Mines Labour Welfare Commissionerate | The department's offices and contact pages provide the address and phone separately. [Official offices](https://mnm.punjab.gov.pk/our_offices), [official phone](https://mnm.punjab.gov.pk/contact_us) |
| Lahore Workers Welfare Fund Board | The federal Fund publishes the provincial board's address and office phone in two government directories. [MIS contact page](https://mis.wwf.gov.pk/contact-us), [Fund directory](https://wwf.gov.pk/Detail/NDBiMTVlOWUtNjJlYS00MjQ0LWJhYmMtYzhjMmI4YWFkNWIz) |

Seven entries are eligible for lookup in three districts. Two more district entries remain unverified for directions.
The Vehari page confirms its district labour office with no street address. A live Places search supplied a candidate,
which remains excluded. The Khushab district directory confirms the office phone and gives no street address.
[Sourced Vehari office](https://vehari.punjab.gov.pk/labour), [Khushab directory](https://khushab.punjab.gov.pk/contact_us)

The primary Labour Department, PESSI and EOBI sites did not return usable official office directories in this
environment. The provincial development plans confirm some district office projects and give no visitable street
addresses. A federal procurement notice confirms EOBI premises in Punjab but leaves worker-facing contact details and
most street addresses unresolved. The Law and Justice Commission's District Legal Empowerment Committee directory
publishes contact numbers but omits street addresses. These findings do not extend directions coverage. [Labour
Department](https://labour.punjab.gov.pk/contact_us), [PESSI directorates](https://pessi.punjab.gov.pk/directorates),
[EOBI](https://www.eobi.gov.pk/), [Punjab development plan](https://pnd.punjab.gov.pk/system/files/LABOUR%20%26%20HR%20DEVELOPMENT_1.pdf#page=2),
[PPRA tender](https://epms.ppra.gov.pk/public/tenders/tender-details/TS0000003628E),
[District Legal Empowerment Committee directory](https://ljcp.gov.pk/Detail/MDg1NWU3M2QtYTBkMS00MWRiLWJlYWMtZTlhMDNiN2RkNTM4)

Empty results contain only the sourced Punjab emergency numbers, **15** for police and **1122** for Rescue, with copy
that limits their scope to an emergency in Punjab. [Punjab Police](https://www.punjabpolice.gov.pk/contact_details),
[Punjab Emergency Services Department](https://www.rescue.gov.pk/)

## HTTP and consent

Authenticate with the existing bearer token. Select a district with
`GET /api/v1/places/help-nearby?district=Lahore&kind=labour`. Browser clients can instead submit
`X-HaqMera-District: Lahore` with an absent district query parameter. Use `encodeURIComponent` for a non-ASCII
district header. Query options `language=ur|pa|en` and `script=native|roman` override the reply preference.
`kind` accepts `labour`, `harassment`, `mines`, `workers_welfare`, `social_security`, `pension`, or
`legal_aid`. The last three currently have no entries verified for directions. With no district or coordinates, the service reads only the caller's
employment mirror and uses its saved district if employment details consent is active and the saved province is
Punjab or unset. An explicit district wins over the profile. Without coordinates the service can identify offices
by district and leaves distance and time unset.

For location, show an explicit **Use approximate location once** action and explain that a rounded point will be
sent to Google Maps to estimate driving distance. Obtain device permission after that action, round each axis to
two decimal places on the client, and send only the rounded coordinates in these two headers:

```http
GET /api/v1/places/help-nearby?kind=labour
Authorization: Bearer <id-token>
X-HaqMera-Location: 31.56,74.31
X-HaqMera-Location-Consent: yes
```

The server validates and re-rounds the coordinates to 0.01° (about 1.1 km latitude and 0.8–1.0 km longitude in
Pakistan). Geo headers are one-request input, including for retries. Use a new user action after a failed attempt.
Bare coordinates return 403, malformed inputs 422, and duplicate or unknown query fields are rejected. Never place
coordinates in the URL, assistant payload, WebSocket messages, analytics, or browser persistence. The app does not
persist coordinates in Firestore, caches, logs, traces, or response links. A Maps directions link has only the
public destination. The worker decides whether to open it and whether to share location with Google Maps there.

`data.status` is `found`, `no_verified_offices`, `needs_district`, or `routes_unavailable`. The response is
private and marked `no-store`. In a district result render the name, address, office phone where present, source
citation and directions action. An optional separate `phone_source_url` applies to the published number. If
`basis=driving_distance`, the list is up to five destinations within 30 km by car, ranked among registry entries
for which Google returned a usable route. `distance_meters`, `distance_label` and `travel_time_seconds` are
traffic-unaware estimates from the rounded origin. Resolved no-match lookups stay empty. A budget, timeout or
provider error falls back to verified district results when available. Display the Google Maps attribution near
results carrying `maps_attribution`, using Google's visual guidelines. The worker opens the destination link by
choosing the button.

Cloud Run creates platform request logs with an HTTP URL. Use the district header in the production client and
exclude this endpoint's request logs before exposing district query lookup there. Apply the exclusion at all
persisting sinks and check that tracing, proxies, app access logs and analytics omit URL queries and the
`X-HaqMera-*` request headers. Keep application logs and traces limited to operational metadata. Configure log sinks in your own project. [Cloud Run logging](https://docs.cloud.google.com/run/docs/logging),
[Cloud Logging exclusions](https://cloud.google.com/logging/docs/routing/overview),
[Google Maps attribution requirements](https://developers.google.com/maps/documentation/routes/policies)

Example sink exclusion filter. Replace the service name with your API service:

```text
resource.type="cloud_run_revision"
resource.labels.service_name="YOUR_API_SERVICE"
log_id("run.googleapis.com/requests")
httpRequest.requestUrl =~ "/api/v1/places/help-nearby([/?]|$)"
```

## Assistant and Live

The standard assistant and turn-based voice can deterministically route phrases such as “mujhe qareeb labour office
batao”. The explicit button contract uses `action: "NAVIGATION"` (or `"GENERAL_HELP"` /
`"SUPPORT_CENTRE_SEARCH"`) with `action_payload: {"help_nearby": true, "kind": "labour"}`. `district` is
optional in that payload. Render `results[].data.help_nearby`. Generic app help and the existing topic referrals
keep their current entry points. Immediate safety routing takes precedence.

Live's `find_help_nearby` accepts optional `district` and `kind` and runs under the socket's verified principal.
The `find_help_nearby` WebSocket event carries the authoritative result for the card. The model receives a short
message with the office name and directions offer, or a district prompt or verified Punjab emergency fallback.
For driving estimates, take a separate location action in the client and call the HTTP route. Display route figures
as numbers in the card and keep them out of the speech payload. Google lists synthesizing driving times as an
example of prohibited derived content. District-only speech cannot establish a distance, so it omits that figure.
[Routes content restrictions](https://developers.google.com/maps/documentation/routes/policies)

## Google Maps Platform facts checked on 2026-12-01

| Capability | Documentation and live evidence |
| --- | --- |
| Text Search (New) | `POST /v1/places:searchText`. ADC with the cloud-platform scope and `X-Goog-User-Project` succeeded in the project. A `languageCode=ur`, `regionCode=PK` search returned an Urdu formatted address and an English display name for the Lahore secretariat. The name language depends on available data. The Urdu listing's street wording differs from the official address. The app uses English for strict matching against an official listing, and locally rendered copy for display. [Text Search](https://developers.google.com/maps/documentation/places/web-service/text-search), [OAuth setup](https://developers.google.com/maps/documentation/places/web-service/get-api-key) |
| Nearby Search (New) | `POST /v1/places:searchNearby` with a circular location restriction, `rankPreference=DISTANCE`, `includedTypes=["government_office"]`, `languageCode=ur` and `regionCode=PK` returned two IDs on a public test origin. It supplies candidate places, and the broad type cannot establish a labour office or an official address. Used in probes only. [Nearby Search](https://developers.google.com/maps/documentation/places/web-service/nearby-search) |
| Routes and distance | `POST /distanceMatrix/v2:computeRouteMatrix` with ADC, a synthetic Lahore origin, `DRIVE`, `TRAFFIC_UNAWARE` and `regionCode=PK` returned valid distance and duration for a probe with two published destinations. The app requests only `originIndex,destinationIndex,status,condition,distanceMeters,duration`. [REST reference](https://developers.google.com/maps/documentation/routes/reference/rest/v2/TopLevel/computeRouteMatrix), [billing and features](https://developers.google.com/maps/documentation/routes/usage-and-billing), [Pakistan coverage](https://developers.google.com/maps/coverage) |
| Geocoding | v4 documents address, location and place ID conversion, with API key or scoped OAuth. A minimal ADC probe to `geocode.googleapis.com/v4/geocode/address/…` with `regionCode=PK` and `languageCode=ur` returned 403 `SERVICE_DISABLED`. Routes accepts the official addresses directly. Geocoding was left disabled. [Geocoding v4](https://developers.google.com/maps/documentation/geocoding/start-v4), [authentication](https://developers.google.com/maps/documentation/geocoding/get-api-key-v4) |
| Directions link | `https://www.google.com/maps/dir/?api=1&destination=…` uses no API key. The keyless HTTP probe returned a Maps HTML page. Browser rendering, turn-by-turn navigation and office arrival were outside the probe. [Maps URLs](https://developers.google.com/maps/documentation/urls/get-started#directions-action) |

Only official Pakistani government sources verify offices. When optional enrichment is enabled, the service searches the
first verified public office from an explicitly supplied district. It requires a single unique Google place ID
that agrees on the official name, address and district. Its bounded, process-local cache stores only that ID,
expiration time and the public registry entry key. It stores no formatted address, location, provider response
or routing data. Saved-district and voice lookups use the directory and do not query Places. [Places caching
and attribution rules](https://developers.google.com/maps/documentation/places/web-service/policies)

### Pricing and live measurements

Global first paid-tier rates retrieved **2026-12-01**. Listed free caps are monthly per SKU. Maps URLs are a keyless
navigation feature. The application guard uses paid-tier rates even within the free cap. [Global pricing
list](https://developers.google.com/maps/billing-and-pricing/pricing)

| SKU | Free monthly cap | First paid tier |
| --- | ---: | ---: |
| Text Search Essentials (IDs Only) | Unlimited | No charge |
| Text Search Pro (`places.id,places.displayName,places.formattedAddress`) | 5,000 | USD 32 / 1,000 requests |
| Nearby Search Pro (minimum tier even with only `places.id`) | 5,000 | USD 32 / 1,000 requests |
| Compute Route Matrix Essentials | 10,000 | USD 5 / 1,000 origin × destination elements |
| Geocoding | 10,000 | USD 5 / 1,000 requests |

One lookup reserves enough configuration budget for either a single text search or all eligible route elements.
At present, the broadest location lookup uses seven elements, estimated at USD 0.035 at the first paid tier.
No request combines the two APIs or retries automatically. One public place ID cache hit costs USD 0 in Maps calls.
Provider operations have a 2.5-second default total deadline and a process-wide concurrency ceiling of eight, with
six requests per minute per caller and a fail-closed shared Firestore limiter in Firestore deployments. Adjust Google
API quotas separately if enabling paid lookup at scale.

| Live probe with public destinations and synthetic origin | Output | Workstation time | Paid-tier equivalent |
| --- | --- | ---: | ---: |
| Urdu Text Search (Lahore) | 200, one candidate, mixed-language response | 391 ms | USD 0.032 |
| Urdu Nearby Search | 200, two candidate IDs | 82 ms | USD 0.032 |
| Urdu Text Search (Vehari) | 200, one unverified candidate | 242 ms | USD 0.032 |
| Two-element driving matrix | 200, 1,119 m / 212 s and 5,553 m / 785 s | 191 ms | USD 0.010 |
| Keyless directions link | 200, 222,931 bytes of HTML | 381 ms | No Maps API call |
| Application adapter Text Search, first call with credential refresh | Valid response, strict matcher did not accept a Google pin | 1,291 ms | USD 0.032 |
| Application adapter one-element matrix | 1,119 m / 212 s | 428 ms | USD 0.005 |
| Geocoding v4 | 403 `SERVICE_DISABLED` | 176 ms | No successful billable call |

The successful paid-tier equivalent totals **USD 0.143**. One earlier adapter attempt with duplicate quota-project
headers failed. Counting that attempt at full list price increases the estimate to USD 0.175. Both estimates exclude
free usage and discounts. The actual bill was not checked. These are single samples, with ADC acquisition outside
the standalone request measurements and inside the application adapter measurement on its first call.

### Setup

- The directory, assistant and Live tool work with both Maps services disabled.
- Enable `PLACES_ROUTES_ENABLED=true` and set `PLACES_PROJECT=YOUR_PROJECT_ID` for explicit-location driving
  estimates. For optional pin matching set `PLACES_TEXT_SEARCH_ENABLED=true`. The cloud project needs active
  billing. The backend uses ADC and the quota project header. Grant the Cloud Run identity project
  `serviceusage.services.use` if needed and check the first request using that identity before rollout. Probes
  here used workstation ADC. [Google Maps security guidance](https://developers.google.com/maps/api-security-best-practices)
- Tune `PLACES_REQUEST_COST_LIMIT_USD` (default 0.04), `PLACES_MAX_ROUTE_DESTINATIONS` (8),
  `PLACES_MAX_NEARBY_KM` (30), `PLACES_TIMEOUT_SECONDS` (2.5), `PLACES_RATE_PER_MINUTE` (6), and
  `PLACES_PLACE_ID_TTL_SECONDS` (86,400). If the eligible registry set exceeds the budget or the destination
  ceiling, the coordinate lookup falls back to district lookup. Consider district selection as coverage grows.
- For the Maps-enabled client, publish the terms of use and privacy policy required by Google Maps Platform, describe
  the one-time sharing with Google, and apply Google Maps attribution in the card. [Places API policies](https://developers.google.com/maps/documentation/places/web-service/policies)
- ADC worked, so a key is unnecessary. If a future provider path requires one, use Google Cloud Console Keys &
  Credentials to create a dedicated server-side key. Set application restrictions to **IP addresses** with only
  the backend's fixed NAT egress IPs and API restrictions to the specific API it calls (**Places API (New)**,
  **Routes API**, or **Geocoding API**). Load it from Secret Manager through the backend and send it as
  `X-Goog-Api-Key`. The current adapter implements ADC only. [Key setup](https://developers.google.com/maps/documentation/places/web-service/get-api-key),
  [key restrictions](https://developers.google.com/maps/api-security-best-practices)

Enable `places.googleapis.com` and `routes.googleapis.com` in your project if using these features. These are
global project API enablements with usage-based Maps billing.

## Verification

```bash
gcloud emulators firestore start --host-port=127.0.0.1:8142 --project=demo-haqmera
FIRESTORE_EMULATOR_HOST=127.0.0.1:8142 GOOGLE_CLOUD_PROJECT=demo-haqmera uv run pytest
FIRESTORE_EMULATOR_HOST=127.0.0.1:8142 GOOGLE_CLOUD_PROJECT=demo-haqmera uv run pytest backend/tests_p7/places
uv run ruff check backend scripts && uv run ruff format --check backend scripts
```
