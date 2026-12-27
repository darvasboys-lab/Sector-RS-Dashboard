package in.trinity.pocket.large;
import android.app.PendingIntent;
import android.appwidget.*;
import android.content.*;
import android.graphics.*;
import android.content.res.Configuration;
import android.os.Build;
import android.os.Bundle;
import android.util.SizeF;
import android.widget.RemoteViews;
import java.time.Instant;
import java.util.*;

/** Second native home-screen provider; no independent authentication or polling. */
public final class DashboardWidget extends AppWidgetProvider {
    static int[] ids(Context c){return AppWidgetManager.getInstance(c).getAppWidgetIds(new ComponentName(c,DashboardWidget.class));}
    @Override public void onUpdate(Context c,AppWidgetManager m,int[] ids){
        render(c,Widget.cached);Sync.schedule(c,true);
    }
    @Override public void onAppWidgetOptionsChanged(Context c,AppWidgetManager m,int id,Bundle options){
        // Redraw cached data immediately when the launcher changes cell allocation.
        renderOne(c,m,id,Widget.cached,options);
    }
    @Override public void onDisabled(Context c){Widget.stopIfUnused(c);}
    @Override public void onReceive(Context c,Intent i){
        super.onReceive(c,i);
        if(Intent.ACTION_BOOT_COMPLETED.equals(i.getAction())&&ids(c).length>0)Sync.schedule(c,true);
    }
    static void render(Context c,List<Portfolio.Face> faces){
        int[] all=ids(c);if(all.length==0)return;
        AppWidgetManager m=AppWidgetManager.getInstance(c);
        for(int id:all)renderOne(c,m,id,faces,m.getAppWidgetOptions(id));
    }
    private static void renderOne(Context c,AppWidgetManager m,int id,List<Portfolio.Face> faces,Bundle options){
        if(options==null)options=new Bundle();
        DashboardModel d=new DashboardModel(faces,Feed.prefs(c).getBoolean("hide",false),Instant.now());
        String site=Feed.server(c);
        Intent tap=site.isEmpty()||d.hidden||faces.isEmpty()?new Intent(c,Main.class):new Intent(Intent.ACTION_VIEW,android.net.Uri.parse(site+"/"));
        PendingIntent click=PendingIntent.getActivity(c,43,tap,PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);
        if(Build.VERSION.SDK_INT>=31){
            ArrayList<SizeF> sizes=options.getParcelableArrayList(AppWidgetManager.OPTION_APPWIDGET_SIZES);
            if(sizes!=null&&!sizes.isEmpty()&&sizes.size()<=4){
                Map<SizeF,RemoteViews> responsive=new LinkedHashMap<>();
                for(SizeF size:sizes)if(size!=null&&size.getWidth()>0&&size.getHeight()>0)
                    responsive.put(size,views(c,d,click,size.getWidth(),size.getHeight()));
                if(!responsive.isEmpty()){m.updateAppWidget(id,new RemoteViews(responsive));return;}
            }
        }
        boolean landscape=c.getResources().getConfiguration().orientation==Configuration.ORIENTATION_LANDSCAPE;
        int w=options.getInt(landscape?AppWidgetManager.OPTION_APPWIDGET_MAX_WIDTH:AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH,140);
        int h=options.getInt(landscape?AppWidgetManager.OPTION_APPWIDGET_MIN_HEIGHT:AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT,140);
        m.updateAppWidget(id,views(c,d,click,w,h));
    }
    private static RemoteViews views(Context c,DashboardModel d,PendingIntent click,float w,float h){
        RemoteViews v=new RemoteViews(c.getPackageName(),R.layout.dashboard);
        v.setImageViewBitmap(R.id.dashboard_tile,draw(d,w,h));
        v.setContentDescription(R.id.dashboard_tile,d.description());
        v.setOnClickPendingIntent(R.id.dashboard_hit,click);
        return v;
    }
    static void text(Canvas c,Paint p,String value,float x,float y,float size,float limit,int color,boolean bold){
        p.setTypeface(Typeface.create("sans-serif",bold?Typeface.BOLD:Typeface.NORMAL));p.setTextSize(size);p.setColor(color);
        float width=p.measureText(value);if(width>limit)p.setTextSize(size*limit/width);
        c.drawText(value,x,y,p);
    }
    static Bitmap drawWide(DashboardModel d){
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
    static Bitmap draw(DashboardModel d,float width,float height){
        // Preserve the previous spacious arrangement for existing wide placements.
        // New 2x2 allocations use a vertically stacked layout with no side gutters.
        if(DashboardSize.wide(width,height))return drawWide(d);
        int h=DashboardSize.compactHeight(width,height);
        Bitmap b=Bitmap.createBitmap(480,h,Bitmap.Config.ARGB_8888);
        Canvas c=new Canvas(b);
        Paint p=new Paint(Paint.ANTI_ALIAS_FLAG);
        p.setShader(new LinearGradient(0,0,480,h,0xff111a26,0xff182b3d,Shader.TileMode.CLAMP));
        c.drawRoundRect(0,0,480,h,32,32,p);p.setShader(null);
        // Use the available height for whitespace, keeping glyphs in proportion.
        float y=h/480f, f=Math.min(1f,y);
        int gray=DashboardModel.MUTED,green=DashboardModel.GREEN,red=DashboardModel.RED,white=DashboardModel.WHITE;
        text(c,p,"TRINITY POCKET",24,35*y,26*f,300,DashboardModel.GOLD,true);
        text(c,p,d.status,348,35*y,21*f,109,"LIVE".equals(d.status)?green:gray,true);
        if(d.hidden){
            text(c,p,"Privacy mode",24,217*y,40*f,432,white,true);
            text(c,p,"Tap to open settings",24,255*y,25*f,432,gray,false);return b;
        }
        int[] dots=d.health==null?null:d.health.dots;
        for(int i=0;i<3;i++){
            int dot=dots==null||i>=dots.length?0xff8796a8:dots[i];
            p.setColor(dot==AccountFaces.GREEN?green:dot==AccountFaces.RED?red:gray);
            c.drawCircle(31+23*i,57*y,8*f,p);
        }
        text(c,p,DashboardModel.time(d.health),100,65*y,22*f,355,gray,false);
        compactMetric(c,p,24,y,f,"TODAY",d.today,DashboardModel.time(d.today));
        compactMetric(c,p,252,y,f,"TOTAL",d.total,"Since start · "+DashboardModel.time(d.total));
        p.setColor(0xff34465a);c.drawRect(24,174*y,456,175*y,p);
        text(c,p,"BREADTH",24,205*y,25*f,145,gray,true);
        text(c,p,DashboardModel.value(d.breadth),180,205*y,31*f,125,DashboardModel.breadthTone(d.breadth),true);
        text(c,p,DashboardModel.time(d.breadth),320,205*y,21*f,136,gray,false);
        int alertCount=Math.min(3,d.alerts.size());
        float rowHeight=alertCount==0?48:39;
        if(d.holdings.isEmpty())text(c,p,"No holdings",24,270*y,26*f,432,gray,false);
        for(int i=0;i<d.holdings.size();i++){
            Portfolio.Face holding=d.holdings.get(i);float top=218+i*rowHeight;
            boolean alert=false;for(Portfolio.Face a:d.alerts)if(a.name.equals(holding.name))alert=true;
            p.setColor(0xff203246);c.drawRoundRect(22,top*y,458,(top+rowHeight-4)*y,10,10,p);
            text(c,p,holding.name,33,(top+rowHeight*.68f)*y,27*f,170,alert?red:white,true);
            text(c,p,holding.value(),210,(top+rowHeight*.68f)*y,30*f,135,DashboardModel.tone(holding),true);
            text(c,p,holding.time,350,(top+rowHeight*.68f)*y,21*f,99,gray,false);
        }
        for(int i=0;i<alertCount;i++){
            Portfolio.Face a=d.alerts.get(i);
            text(c,p,a.name+" "+a.value()+" · "+a.time,24,(353+24*i)*y,22*f,432,red,true);
        }
        if(d.gift!=null)text(c,p,"GIFT NIFTY "+d.gift.value()+" · "+d.gift.time,24,432*y,25*f,432,DashboardModel.tone(d.gift),true);
        text(c,p,"Synced "+d.updated+" IST",24,465*y,21*f,432,gray,false);
        return b;
    }
    private static void compactMetric(Canvas c,Paint p,float x,float y,float f,String label,Portfolio.Face face,String stamp){
        text(c,p,label,x,91*y,24*f,207,DashboardModel.MUTED,true);
        text(c,p,DashboardModel.value(face),x,137*y,44*f,207,DashboardModel.tone(face),true);
        text(c,p,stamp,x,160*y,21*f,207,DashboardModel.MUTED,false);
    }
    static void metric(Canvas c,Paint p,float x,String label,Portfolio.Face f,int color,String sub){
        text(c,p,label,x,89,22,190,DashboardModel.MUTED,false);
        text(c,p,DashboardModel.value(f),x,134,43,190,color,true);
        text(c,p,sub,x,163,21,190,DashboardModel.MUTED,false);
    }
}
