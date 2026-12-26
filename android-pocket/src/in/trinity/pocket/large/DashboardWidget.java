package in.trinity.pocket.large;
import android.app.PendingIntent;
import android.appwidget.*;
import android.content.*;
import android.graphics.*;
import android.widget.RemoteViews;
import java.time.Instant;
import java.util.*;

/** Second native home-screen provider; no independent authentication or polling. */
public final class DashboardWidget extends AppWidgetProvider {
    static int[] ids(Context c){return AppWidgetManager.getInstance(c).getAppWidgetIds(new ComponentName(c,DashboardWidget.class));}
    @Override public void onUpdate(Context c,AppWidgetManager m,int[] ids){
        render(c,Widget.cached);Sync.schedule(c,true);
    }
    @Override public void onDisabled(Context c){Widget.stopIfUnused(c);}
    @Override public void onReceive(Context c,Intent i){
        super.onReceive(c,i);
        if(Intent.ACTION_BOOT_COMPLETED.equals(i.getAction())&&ids(c).length>0)Sync.schedule(c,true);
    }
    static void render(Context c,List<Portfolio.Face> faces){
        int[] all=ids(c);if(all.length==0)return;
        DashboardModel d=new DashboardModel(faces,Feed.prefs(c).getBoolean("hide",false),Instant.now());
        RemoteViews v=new RemoteViews(c.getPackageName(),R.layout.dashboard);
        v.setImageViewBitmap(R.id.dashboard_tile,draw(d));
        v.setContentDescription(R.id.dashboard_tile,d.description());
        String site=Feed.server(c);
        Intent tap=site.isEmpty()||d.hidden||faces.isEmpty()?new Intent(c,Main.class):new Intent(Intent.ACTION_VIEW,android.net.Uri.parse(site+"/"));
        v.setOnClickPendingIntent(R.id.dashboard_hit,PendingIntent.getActivity(c,43,tap,PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT));
        AppWidgetManager.getInstance(c).updateAppWidget(all,v);
    }
    static void text(Canvas c,Paint p,String value,float x,float y,float size,float limit,int color,boolean bold){
        p.setTypeface(Typeface.create("sans-serif",bold?Typeface.BOLD:Typeface.NORMAL));p.setTextSize(size);p.setColor(color);
        float width=p.measureText(value);if(width>limit)p.setTextSize(size*limit/width);
        c.drawText(value,x,y,p);
    }
    static Bitmap draw(DashboardModel d){
        Bitmap b=Bitmap.createBitmap(720,360,Bitmap.Config.ARGB_8888);
        Canvas c=new Canvas(b);Paint p=new Paint(Paint.ANTI_ALIAS_FLAG);
        p.setShader(new LinearGradient(0,0,720,360,0xff111a26,0xff182b3d,Shader.TileMode.CLAMP));
        c.drawRoundRect(0,0,720,360,42,42,p);p.setShader(null);
        int gray=DashboardModel.MUTED,green=DashboardModel.GREEN,red=DashboardModel.RED;
        text(c,p,"TRINITY POCKET",30,47,24,230,DashboardModel.GOLD,true);
        text(c,p,d.status,265,47,20,125,"LIVE".equals(d.status)?green:gray,true);
        if(d.hidden){
            text(c,p,"Privacy mode",30,155,38,660,DashboardModel.WHITE,true);
            text(c,p,"Portfolio details hidden · tap to open settings",30,196,22,660,gray,false);return b;
        }
        int[] dots=d.health==null?null:d.health.dots;
        for(int i=0;i<3;i++){int dot=dots==null||i>=dots.length?0xff8796a8:dots[i];p.setColor(dot==AccountFaces.GREEN?green:dot==AccountFaces.RED?red:gray);c.drawCircle(490+23*i,39,8,p);}
        text(c,p,DashboardModel.time(d.health),560,47,19,130,gray,false);
        metric(c,p,30,"TODAY",d.today,DashboardModel.tone(d.today),DashboardModel.time(d.today));
        metric(c,p,265,"TOTAL",d.total,DashboardModel.tone(d.total),"Since start · "+DashboardModel.time(d.total));
        metric(c,p,500,"BREADTH",d.breadth,DashboardModel.breadthTone(d.breadth),DashboardModel.time(d.breadth));
        if(d.holdings.isEmpty())text(c,p,"No holdings to display",30,230,23,660,gray,false);
        for(int i=0;i<d.holdings.size();i++){
            Portfolio.Face f=d.holdings.get(i);float x=30+221*i;
            p.setColor(0xff203246);c.drawRoundRect(x,187,x+208,273,14,14,p);
            boolean alert=false;for(Portfolio.Face a:d.alerts)if(a.name.equals(f.name))alert=true;
            text(c,p,f.name,x+13,211,23,182,alert?red:DashboardModel.WHITE,true);
            text(c,p,f.value(),x+13,241,28,182,DashboardModel.tone(f),true);
            text(c,p,f.time,x+13,263,17,182,gray,false);
        }
        if(!d.alerts.isEmpty()){
            StringJoiner warning=new StringJoiner("  ·  ");for(Portfolio.Face a:d.alerts)warning.add(a.name+" "+a.value()+" "+a.time);
            text(c,p,warning.toString(),30,304,22,660,red,true);
        }else if(d.gift!=null){
            text(c,p,"GIFT NIFTY  "+d.gift.value()+"  ·  "+d.gift.time,30,304,23,660,DashboardModel.tone(d.gift),true);
        }
        if(!d.alerts.isEmpty()&&d.gift!=null)text(c,p,"GIFT "+d.gift.value()+" · "+d.gift.time,30,336,17,300,DashboardModel.tone(d.gift),true);
        text(c,p,"Synced "+d.updated+" IST",350,336,18,340,gray,false);
        return b;
    }
    static void metric(Canvas c,Paint p,float x,String label,Portfolio.Face f,int color,String sub){
        text(c,p,label,x,89,22,190,DashboardModel.MUTED,false);
        text(c,p,DashboardModel.value(f),x,134,43,190,color,true);
        text(c,p,sub,x,163,21,190,DashboardModel.MUTED,false);
    }
}
