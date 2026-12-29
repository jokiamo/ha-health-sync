# Health Sync for Home Assistant

[Guida rapida / Quick setup](SUPPORT.md) · [Privacy](PRIVACY.md)

Free, local integration for the Health Sync iOS app. No central health-data cloud.
License: MIT. **0.2.0 · Automatic sidebar dashboard and family profiles.**

## Install / Installazione

Requires Home Assistant 2025.1+ and an externally reachable HTTPS address.
Tested on Home Assistant Core 2025.1.4. Back up Home Assistant before updating. Keep existing entries to preserve their history.

- HACS: add `https://github.com/jokiamo/ha-health-sync` as a **custom repository**, category Integration, install and restart HA. This is not a listing in HACS's default catalog.
- Manual: copy `custom_components/health_sync` into your HA `config/custom_components`, then restart.
- Settings → Devices & services → Add integration → **Health Sync**. Enter a profile name and your own HA HTTPS origin. Use a separate profile per person.
- Open **Health Sync** in the sidebar and choose **Pair device**. No YAML, entry ID or resource registration is needed. The panel loads the card directly and checks for visible profiles every 30 seconds. Refresh the browser after the first installation if needed.
- **Italiano** — Apri Health Sync nel menu laterale e premi **Associa dispositivo** nel profilo corretto. La scheda si carica automaticamente. I nuovi profili autorizzati compaiono entro 30 secondi o premendo Aggiorna. Il QR rimane nascosto fino alla richiesta. Gli amministratori vedono tutti i profili.

The card uses the HA theme. Choose **Pair device / Associa dispositivo**, then scan or import the QR in the iOS app and save the connection. The app appends `-ack` to the webhook URL. Keep the QR private: possession permits writes to that profile. No Apple health data is returned by that webhook.

## Privacy and access

Administrators can access all profiles, import, delete and revoke pairing. The optional profile owner can read and export their own history, pair a device and share selected latest values. A pairing token allows writes to the whole profile. Revoking pairing invalidates every linked device. Sharing is separate from pairing.

### Family / Famiglia

Create one profile per person. Select a person linked to an active HA account at creation. The account ID is fixed, so reassigning a person never transfers medical history. Unassigned and existing profiles stay admin-only. Use a new profile for a new owner. Only the owner can select **Family**, choose a recipient and metrics, and save or revoke. A recipient can copy or retain values already seen. Revocation stops subsequent reads, and an open shared card refreshes every 30 seconds.

Crea un profilo per ogni persona e seleziona la persona collegata al suo account HA. Il collegamento resta con lo stesso account anche se la persona cambia. Gli amministratori mantengono accesso completo. I vecchi profili restano riservati agli amministratori. Dal proprio account apri **Famiglia**, scegli il destinatario, seleziona le metriche e salva. La condivisione è disattivata inizialmente. **Revoca** blocca le letture successive, senza cancellare copie già salvate. Non abilitare i sensori per condividere dati privati.

Optional manual Lovelace layout only: add the JavaScript module `/health_sync/health-sync-card.js` as a dashboard resource and use one card per profile on a grid. Use neutral titles if the dashboard configuration is visible to other users.

```yaml
type: grid
columns: 2
square: false
cards:
  - type: custom:health-sync-card
    entry_id: REPLACE_FIRST_ENTRY_ID
    title: Profilo A
  - type: custom:health-sync-card
    entry_id: REPLACE_SECOND_ENTRY_ID
    title: Profilo B
```

Android preview clients can send `health_connect` batches using the same ACK contract. Use a separate test profile. The latest write for the same metric and day replaces the earlier value, so do not mix iOS and Android sources in one profile.

Optional metric sensors are disabled by default. Enabling them exposes their values through HA states and potentially Recorder, dashboards, automations and other installed integrations. Configure your HA permissions, Recorder exclusions and backups accordingly. Removing an integration entry preserves its database; use the card's explicit delete operation before removal if you want to delete that profile's data. Exports and backups must be deleted separately.

## Existing personal installation / Migrazione

1. Back up your HA configuration and `apple_health.sqlite3`; preserve the old integration and iPhone installation.
2. Finish all pending batches in the iPhone app before changing servers or QR codes.
3. Configure the new integration alongside the existing `health_sync_ack` component. It uses a different token and a separate database under `.storage/health_sync/`.
4. In the new profile's dashboard card, select **Import legacy archive / Importa archivio precedente**. The fixed source is HA's `config/apple_health.sqlite3`. It is opened read-only; import does not overwrite existing destination dates. The source schema comes from the existing personal backend: `steps`, `metrics`, optional `health_sync_receipts`.
5. Compare coverage and latest dates privately, then pair the app with the new profile and test manual sync.
6. Only after verification, disable the old webhook/automations. Keep the backup until migration is accepted.

The importer has automated tests using synthetic data, but has **not** been run against the owner's health database. Unsupported schemas fail rather than being rewritten. Do not copy health databases into this repository.

## Protocol and completion events

`GET /api/webhook/<token>-ack` returns `ready=true, protocol=1`.
`POST` accepts the current iOS JSON format, with `source=apple_health`, UUID `sync_id` and `batch_id`, `batch_index`, `batch_total`, `final_batch` and daily metric rows. Maximum request size: 75,000 bytes. Dates are ISO calendar dates; absent metrics are not converted to zero.

ACK `committed=true` is returned only after SQLite commit. Repeated identical batches are acknowledged without rewriting data. Reusing an ID or index with conflicting data is rejected. All batches must arrive before a `health_sync_completed` event is emitted, with `entry_id` and `sync_id`. Subscribe to that event in an HA automation for notifications. Events are best-effort after commit: a process crash can prevent a notification, but must not cause duplicate health records. No personal notification target is hard-coded.

Administration API: `/api/health_sync/<entry_id>/pairing`, `/qr`, `/history`, `/export` (GET); `/revoke`, `/import_legacy` (POST). DELETE `/data` additionally requires header `X-Health-Sync-Confirm: <entry_id>`.

## iOS subscriptions

This integration stays free. The companion iOS app is being prepared for StoreKit subscriptions (€1.99/month or €19.99/year in the intended EUR storefront). Manual synchronization and existing data remain available without Premium. iOS determines background execution: no fixed-time delivery guarantee.

## Release status and support

Run `python -m unittest discover -s tests -v`. CI also runs Hassfest and HACS validation.
Before a stable release: clean HA OS and Container installs, end-to-end iPhone pairing, permission/revocation tests, real migration verification, notification checks, accessibility review and iOS StoreKit sandbox tests.

Report bugs in GitHub Issues with HA/iOS/app versions and reproduction steps. Never include webhook tokens, QR codes, medical records, credentials or private endpoints.
