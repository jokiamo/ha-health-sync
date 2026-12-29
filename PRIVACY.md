# Health Sync by Jokiamo · Privacy

## Italiano

Health Sync legge da Apple Salute tramite HealthKit le categorie che autorizzi, come attività, sonno e frequenza cardiaca. Usa questi dati per riepiloghi e storico sul dispositivo e per inviarli via HTTPS all’istanza Home Assistant che configuri, manualmente o con la sincronizzazione automatica abilitata. Il servizio non richiede un archivio sanitario centrale di Jokiamo. I dati sanitari non vengono venduti né usati per pubblicità. Apple gestisce acquisti e rinnovi e l’app verifica il diritto a Premium tramite StoreKit.

L’indirizzo privato è conservato nel portachiavi di iOS. Il QR consente di scrivere nel profilo. Tienilo segreto e revocalo se esposto. Gli amministratori di Home Assistant possono accedere ai profili e ai dati salvati in SQLite. Nelle versioni Family anche l’account associato accede al suo profilo e la condivisione facoltativa rende visibili ai destinatari gli ultimi valori selezionati. I sensori attivati possono rendere disponibili valori ad altri utenti, automazioni e registri.

Puoi disattivare gli invii automatici e revocare i permessi in Salute. Questo non cancella le copie già inviate. Per cancellare lo storico usa il comando di eliminazione del profilo prima di rimuovere l’integrazione. L’amministratore gestisce separatamente registri, esportazioni e backup. Per richieste sui dati del server contatta il suo amministratore. Per domande generali [contatta Jokiamo](SUPPORT.md) senza pubblicare informazioni personali.

## English

Health Sync reads the Apple Health categories you authorize through HealthKit, such as activity, sleep and heart rate. It uses these data for on-device summaries and history and sends them via HTTPS to the Home Assistant instance you configure, manually or when automatic sync is enabled. No central Jokiamo health database is required. Health data are neither sold nor used for advertising. Apple processes purchases and renewals. The app checks Premium access through StoreKit.

The private address is stored in the iOS Keychain. The QR code grants write access to the profile. Keep it secret and revoke it if exposed. Home Assistant administrators can access profiles and data stored in SQLite. Family versions also allow the linked account to access its profile and optional sharing lets selected recipients see the latest selected values. Enabled sensors may expose values to other users, automations and logs.

You can disable automatic sync and revoke permissions in Health. Copies already sent remain on the server. Use the profile's data deletion control before removing the integration to erase its history. Administrators manage logs, exports and backups separately. Contact your server administrator about server data. For general questions [contact Jokiamo](SUPPORT.md) without posting personal information.
