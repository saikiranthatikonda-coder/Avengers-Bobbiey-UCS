package app.bucs;

import android.app.PendingIntent;
import android.appwidget.*;
import android.content.*;
import android.widget.RemoteViews;

/** On the home screen: talk, or see the day. */
public final class Widget extends AppWidgetProvider {
    @Override public void onUpdate(Context c, AppWidgetManager m, int[] ids) {
        RemoteViews v = new RemoteViews(c.getPackageName(), R.layout.widget); PendingIntent talk = go(c, "TALK", 2); v.setOnClickPendingIntent(R.id.w_orb, talk); v.setOnClickPendingIntent(R.id.w_talk, talk); v.setOnClickPendingIntent(R.id.w_day, go(c, "TODAY", 3)); m.updateAppWidget(ids, v);
    }
    static PendingIntent go(Context c, String what, int n) { return PendingIntent.getActivity(c, n, new Intent().setClassName(c, "app.bucs.Press").setAction("app.bucs." + what).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT); }
}
