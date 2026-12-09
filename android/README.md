# Android Companion

Build the Android project with Android Studio, JDK 17, and Android SDK 35. Open this directory as a Gradle project and select **Build APK(s)**. Install the resulting debug APK on two Android 8 or later test devices.

1. Run the updated Conversation Review FastAPI app behind a reachable HTTPS origin. Both phones use that same origin. Protect a shared demo server with proxy rate limits and use persistent storage if you need alerts to survive a restart.
2. On the parent phone, enter the relay origin, create a pairing, and enable parent notifications. Share the child code privately.
3. On the child phone, enter the same origin and the child code together. Review the visible monitoring notice, start monitoring, and grant the app Android notification access.
4. Use **Send a sample advisory alert** on the child phone and **Refresh alerts** on the parent phone. Parent background notifications use Android's periodic scheduler and can arrive later than the 15-minute polling interval.
5. Use fictional messages for the first WhatsApp or Discord tests. The app checks available notification previews and skips group summaries. Messages with hidden previews or unavailable notifications may never reach the detector.

English and supported Manglish phrases are checked with advisory rules on the child phone. The relay receives the source app and matched indicator names and records when the alert arrived. Parents see only their paired alerts. Use **Stop monitoring and clear child pairing** on the child phone or **Revoke parent pairing** on the parent phone. Pairings expire after 30 days. The relay excludes alerts older than 30 days from its feed and removes expired records during subsequent writes. The advisory rules can miss harmful messages and flag innocuous ones.

With **Share a short flagged preview and sender name or chat title** enabled on the child phone, the relay also stores up to 240 characters of the flagged preview and up to 100 characters of the sender display name when the messaging notification supplies one. Other notifications use the chat title, which can identify a group. Contact phone numbers and account IDs are unavailable unless the platform itself includes them in the preview. Reviewers can use the system parental controls separately to set limits after reviewing an alert.
