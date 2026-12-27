package in.trinity.pocket.large;
import android.app.*;
import android.appwidget.*;
import android.content.*;
import android.graphics.*;
import android.widget.*;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.*;
import android.os.*;

public final class Widget extends AppWidgetProvider {
    static final ExecutorService pool=Executors.newSingleThreadExecutor();
    static final AtomicInteger generation=new AtomicInteger();
    static String detail;
    static List<Portfolio.Face> cached=Collections.emptyList();
    static long cachedAt;
    static final Handler ui=new Handler(Looper.getMainLooper());
    static int[] ids(Context c){return AppWidgetManager.getInstance(c).getAppWidgetIds(new ComponentName(c,Widget.class));}
    @Override public void onUpdate(Context c,AppWidgetManager m,int[] ids){Sync.schedule(c,true);}
    @Override public void onDisabled(Context c){stopIfUnused(c);}
    static boolean hasWidgets(Context c){return ids(c).length>0||DashboardWidget.ids(c).length>0;}
    static void stopIfUnused(Context c){if(!hasWidgets(c)){Sync.cancel(c);c.stopService(new Intent(c,Live.class));}}
    @Override public void onReceive(Context c,Intent i){
        super.onReceive(c,i);
        if(Intent.ACTION_BOOT_COMPLETED.equals(i.getAction())&&ids(c).length>0)Sync.schedule(c,true);
    }
    static Bitmap draw(Portfolio.Face f){
        Bitmap b=Bitmap.createBitmap(144,144,Bitmap.Config.ARGB_8888);
        Canvas canvas=new Canvas(b);canvas.scale(.75f,.75f);
        int start=0xff233347,end=0xff101825;
        if(f.pct>.00499){start=0xff137458;end=0xff063c32;}
        if(f.pct<-.00499||"ema".equals(f.kind)){start=0xffa53645;end=0xff571a2a;}
        Paint p=new Paint(Paint.ANTI_ALIAS_FLAG);
        p.setShader(new LinearGradient(0,0,192,192,start,end,Shader.TileMode.CLAMP));
        canvas.drawRoundRect(0,0,192,192,44,44,p);
        p.setShader(null);p.setTextAlign(Paint.Align.CENTER);
        text(canvas,p,f.name,34,57,f.pf?0xffffd578:0xffeffff8);
        if(f.dots!=null){
            for(int i=0;i<f.dots.length;i++){
                p.setColor(f.dots[i]);canvas.drawCircle(48+48*i,103,14,p);
            }
        }else text(canvas,p,f.value(),47,119,0xffffffff);
        text(canvas,p,f.time,25,160,0xffe1e9e7);
        return b;
    }
    static void text(Canvas c,Paint p,String s,int size,int y,int color){
        p.setTypeface(Typeface.create("sans-serif-medium",Typeface.BOLD));p.setColor(color);
        p.setTextSize(size);float width=p.measureText(s);
        if(width>172)p.setTextSize(size*172/width);
        c.drawText(s,96,y,p);
    }
    static void render(Context c,List<Portfolio.Face> faces){
        DashboardWidget.render(c,faces);
        int[] all=ids(c);
        if(all.length==0)return;
        String pkg=c.getPackageName();
        int interval=Rotation.seconds(Feed.prefs(c).getInt("interval",3));
        int layout=interval==5?R.layout.widget_five:interval==10?R.layout.widget_ten:R.layout.widget;
        RemoteViews v=new RemoteViews(pkg,layout);
        v.removeAllViews(R.id.flip);
        Set<String> enabled=Feed.prefs(c).getStringSet("frames",Rotation.DEFAULTS);
        List<Portfolio.Face> selected=Rotation.choose(faces,enabled,Feed.prefs(c).getBoolean("hide",false));
        if(selected.isEmpty())v.addView(R.id.flip,new RemoteViews(pkg,R.layout.face));
        else {Map<Portfolio.Face,Bitmap> rendered=new IdentityHashMap<>();for(Portfolio.Face f:selected){
            RemoteViews child=new RemoteViews(pkg,R.layout.face);
            if(!"logo".equals(f.kind)){
                Bitmap bitmap=rendered.get(f);if(bitmap==null){bitmap=draw(f);rendered.put(f,bitmap);}
                child.setImageViewBitmap(R.id.tile,bitmap);
                child.setContentDescription(R.id.tile,f.name+" "+f.value()+" "+f.time);
            }
            v.addView(R.id.flip,child);
        }}
        String site=Feed.server(c);
        Intent tap=site.isEmpty()||faces.isEmpty()?new Intent(c,Main.class):
            new Intent(Intent.ACTION_VIEW,android.net.Uri.parse(site+"/"));
        v.setOnClickPendingIntent(R.id.hit,PendingIntent.getActivity(c,42,tap,
                PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT));
        AppWidgetManager.getInstance(c).updateAppWidget(all,v);
    }
    static void clear(Context c,String message){
        generation.incrementAndGet();detail=null;cached=Collections.emptyList();cachedAt=0;
        Feed.prefs(c).edit().putString("status",message).apply();
        render(c,Collections.emptyList());
    }
    static void settingsChanged(Context c){
        if(SystemClock.elapsedRealtime()-cachedAt<=60000&&!cached.isEmpty())render(c,cached);
        else{render(c,Collections.emptyList());refresh(c,null);}
    }
    static void refresh(Context context,Runnable done){
        Context c=context.getApplicationContext();
        int ticket=generation.get();
        String url=Feed.server(c);
        pool.execute(()->{
            List<Portfolio.Face> result=Collections.emptyList();
            String status;
            try{
                if(Feed.prefs(c).getBoolean("hide",false))status="Privacy mode · logo only";
                else{
                    result=new Feed(url).read();
                    status="Connected · Cached readings · "+java.time.ZonedDateTime.now(Portfolio.IST).format(java.time.format.DateTimeFormatter.ofPattern("HH:mm"))+" IST";
                }
            }catch(Feed.SignIn e){status="Sign in as Aman to connect.";}
            catch(Exception e){status="Sync unavailable. Check your Trinity URL and connection.";}
            final String note=status;
            final List<Portfolio.Face> cards=result;
            ui.post(()->{
                if(ticket==generation.get()&&url.equals(Feed.server(c))){
                    detail=note;cached=cards;cachedAt=SystemClock.elapsedRealtime();
                    Feed.prefs(c).edit().putString("status",cards.isEmpty()?note:"Connected · Refresh to check your holdings").apply();
                    render(c,cards);
                }
                if(done!=null)done.run();
            });
        });
    }
}
