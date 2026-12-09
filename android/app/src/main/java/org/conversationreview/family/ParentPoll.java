package org.conversationreview.family;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Build;
import org.json.JSONArray;

public final class ParentPoll extends JobService {
    private static final int JOB = 415;
    static void schedule(Context context) {
        context.getSystemService(JobScheduler.class).schedule(new JobInfo.Builder(JOB, new ComponentName(context, ParentPoll.class))
            .setPersisted(true).setPeriodic(15 * 60 * 1000L).setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).build());
    }
    static void cancel(Context context) { context.getSystemService(JobScheduler.class).cancel(JOB); }

    @Override public boolean onStartJob(JobParameters params) {
        Relay.IO.execute(() -> {
            try {
                var prefs = Relay.prefs(this);
                String token = prefs.getString("parent", "");
                if (token.isEmpty()) return;
                JSONArray alerts = Relay.request(prefs.getString("parent_url", ""), "GET", "alerts", token, null).getJSONArray("alerts");
                if (alerts.length() == 0 || !token.equals(prefs.getString("parent", ""))) return;
                long newest = alerts.getJSONObject(0).getLong("id");
                if (newest <= prefs.getLong("seen", 0)) return;
                if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return;
                var manager = getSystemService(NotificationManager.class);
                manager.createNotificationChannel(new NotificationChannel("reviews", "Family safety alerts", NotificationManager.IMPORTANCE_DEFAULT));
                if (!manager.areNotificationsEnabled() ||
                    manager.getNotificationChannel("reviews").getImportance() == NotificationManager.IMPORTANCE_NONE) return;
                var tap = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE);
                manager.notify(JOB, new Notification.Builder(this, "reviews")
                    .setSmallIcon(android.R.drawable.ic_dialog_alert).setContentTitle("Family message review")
                    .setContentText("An advisory alert is ready to review.").setContentIntent(tap).setAutoCancel(true).build());
                prefs.edit().putLong("seen", newest).apply();
            } catch (Exception ignored) {
                // The next scheduled poll can retry.
            } finally { jobFinished(params, false); }
        });
        return true;
    }
    @Override public boolean onStopJob(JobParameters params) { return true; }
}
