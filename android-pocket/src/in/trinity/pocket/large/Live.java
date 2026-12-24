package in.trinity.pocket.large;
import android.app.*;
import android.os.*;
import android.content.*;
public final class Live extends Service {
    static boolean active;
    private final Handler h=new Handler(Looper.getMainLooper());
    private long until;
    public IBinder onBind(Intent i){return null;}
    public int onStartCommand(Intent intent,int flags,int startId){
        if(intent!=null && "stop".equals(intent.getAction())){stopSelf();return START_NOT_STICKY;}
        NotificationManager nm=getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel("quotes","Holdings refresh",NotificationManager.IMPORTANCE_LOW));
        PendingIntent stop=PendingIntent.getService(this,3,new Intent(this,Live.class).setAction("stop"),PendingIntent.FLAG_IMMUTABLE);
        Notification n=new Notification.Builder(this,"quotes").setContentTitle("Trinity Pocket")
            .setContentText("Refreshing holdings about every minute").setSmallIcon(R.drawable.gem)
            .setOngoing(true).addAction(new Notification.Action.Builder(null,"Stop",stop).build()).build();
        startForeground(31,n);
        if(!active){
            active=true;until=SystemClock.elapsedRealtime()+7200000L;
            tick();
        }
        return START_NOT_STICKY;
    }
    void tick(){
        if(!active||SystemClock.elapsedRealtime()>=until||Feed.prefs(this).getBoolean("hide",false)
            ||Feed.server(this).isEmpty()){stopSelf();return;}
        Widget.refresh(this,()->{if(active)h.postDelayed(this::tick,60000);});
    }
    @Override public void onTimeout(int id,int type){stopSelf();}
    @Override public void onDestroy(){active=false;h.removeCallbacksAndMessages(null);super.onDestroy();}
}
