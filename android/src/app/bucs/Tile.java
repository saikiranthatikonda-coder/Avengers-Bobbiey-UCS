package app.bucs;

import android.app.PendingIntent;
import android.content.Intent;
import android.os.Build;
import android.service.quicksettings.TileService;

/** The tile in the phone's quick settings: one press and BUCS listens. */
public final class Tile extends TileService {
    @Override public void onStartListening() { android.service.quicksettings.Tile t = getQsTile(); if (t != null) { t.setState(android.service.quicksettings.Tile.STATE_ACTIVE); t.updateTile(); } }
    @SuppressWarnings("deprecation") @Override public void onClick() {
        Intent i = new Intent().setClassName(this, "app.bucs.Press").setAction("app.bucs.TALK").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        if (Build.VERSION.SDK_INT >= 34) startActivityAndCollapse(PendingIntent.getActivity(this, 1, i, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT)); else startActivityAndCollapse(i);
    }
}
