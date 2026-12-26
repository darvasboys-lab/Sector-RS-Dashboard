package in.trinity.pocket.large;
import java.time.*;
import java.time.format.*;
import java.util.*;

/** Pure dashboard projection of the very same faces used by the classic widget. */
final class DashboardModel {
    static final int GREEN=0xff65ddb3,RED=0xffef7188,MUTED=0xffa9b8c9,WHITE=0xffeff6fb,GOLD=0xffe9c675;
    final Portfolio.Face today,total,breadth,health,gift;
    final List<Portfolio.Face> holdings=new ArrayList<>(),alerts=new ArrayList<>();
    final boolean hidden;
    final String status,updated;
    DashboardModel(List<Portfolio.Face> faces,boolean privacy,Instant now){
        hidden=privacy;
        List<Portfolio.Face> data=privacy?Collections.emptyList():faces;
        today=find(data,"day");total=find(data,"overall");breadth=find(data,"breadth");health=find(data,"health");gift=find(data,"gift");
        for(Portfolio.Face f:data){
            if("holdings".equals(f.kind)&&holdings.size()<3)holdings.add(f);
            if("ema".equals(f.kind))alerts.add(f);
        }
        Portfolio.Face session=find(data,"session");
        String state=privacy?"PRIVATE":"WAITING",stamp="—";
        if(session!=null)try{
            Instant at=Instant.parse(session.time);
            stamp=at.atZone(Portfolio.IST).format(DateTimeFormatter.ofPattern("d MMM HH:mm",Locale.ENGLISH));
            long age=Duration.between(at,now).getSeconds();
            boolean open="OPEN".equals(session.display);
            boolean live=age>=-5&&age<=180&&at.atZone(Portfolio.IST).toLocalDate().equals(now.atZone(Portfolio.IST).toLocalDate())
                &&today!=null&&Double.isFinite(today.pct)&&today.time.matches("\\d{2}:\\d{2}");
            state=open?(live?"LIVE":"DATED"):"CLOSED";
        }catch(Exception ignored){}
        status=state;updated=stamp;
    }
    static Portfolio.Face find(List<Portfolio.Face> faces,String kind){for(Portfolio.Face f:faces)if(kind.equals(f.kind))return f;return null;}
    static String value(Portfolio.Face f){return f==null?"—":f.value();}
    static String time(Portfolio.Face f){return f==null?"—":f.time;}
    static int tone(Portfolio.Face f){
        if(f==null||!Double.isFinite(f.pct))return MUTED;
        return f.pct>.00499?GREEN:f.pct<-.00499?RED:WHITE;
    }
    static int breadthTone(Portfolio.Face f){
        try {double n=Double.parseDouble(value(f).replace("%",""));return n>=50?GREEN:RED;}catch(Exception ignored){return MUTED;}
    }
    String description(){
        if(hidden)return "Trinity Pocket Dashboard, privacy mode";
        StringBuilder s=new StringBuilder("Trinity Pocket Dashboard, ").append(status).append(", synced ").append(updated)
            .append(", today ").append(value(today)).append(" ").append(time(today))
            .append(", total ").append(value(total)).append(" ").append(time(total))
            .append(", breadth ").append(value(breadth)).append(" ").append(time(breadth));
        if(health!=null&&health.dots!=null){s.append(", health ").append(time(health));for(int d:health.dots)s.append(d==AccountFaces.GREEN?" green":d==AccountFaces.RED?" red":" unknown");}
        for(Portfolio.Face f:holdings)s.append(", ").append(f.name).append(" ").append(value(f)).append(" ").append(time(f));
        for(Portfolio.Face f:alerts)s.append(", warning ").append(f.name).append(" ").append(value(f)).append(" ").append(time(f));
        if(gift!=null)s.append(", GIFT Nifty ").append(value(gift)).append(" ").append(time(gift));
        return s.toString();
    }
}
