package in.trinity.pocket.large;
import java.time.*;
import java.util.*;
public final class DashboardModelTest {
    static void check(boolean b,String msg){if(!b)throw new AssertionError(msg);}
    public static void main(String[] args){
        Instant now=Instant.parse("2026-12-23T06:00:00Z");
        List<Portfolio.Face> f=Arrays.asList(
          new Portfolio.Face("TODAY",.46,"11:29","day"),
          new Portfolio.Face("TOTAL",.68,"11:29","overall"),
          new Portfolio.Face("BREADTH",0,"23 Dec 11:00","breadth","33.5%",null),
          new Portfolio.Face("ABC",1.39,"11:29","holdings"),
          new Portfolio.Face("ABC",-1,"11:29 LIVE","ema","EMA30 ↓",null),
          new Portfolio.Face("HEALTH",0,"11:29","health","",new int[]{AccountFaces.RED,AccountFaces.GRAY,AccountFaces.GRAY}),
          new Portfolio.Face("GIFT NIFTY",.4,"22 Dec","gift"),
          new Portfolio.Face("Session",Double.NaN,now.toString(),"session","OPEN",null));
        DashboardModel m=new DashboardModel(f,false,now);
        check(m.status.equals("LIVE")&&m.holdings.size()==1&&m.alerts.size()==1&&m.gift!=null,"dashboard shares live account, holdings and alerts");
        check(DashboardModel.breadthTone(m.breadth)==DashboardModel.RED,"breadth threshold");
        check(m.description().contains("EMA30")&&m.description().contains("GIFT"),"accessibility warning and GIFT");
        check(new DashboardModel(f,false,now.plusSeconds(181)).status.equals("DATED"),"stale sync not live");
        List<Portfolio.Face> dated=new ArrayList<>(f);dated.set(0,new Portfolio.Face("TODAY",.46,"22 Dec","day"));
        check(new DashboardModel(dated,false,now).status.equals("DATED"),"prior close not live");
        DashboardModel hidden=new DashboardModel(f,true,now);
        check(hidden.holdings.isEmpty()&&hidden.alerts.isEmpty()&&hidden.today==null&&hidden.gift==null&&!hidden.description().contains("ABC"),"privacy clears all dashboard data");
        check(new DashboardModel(Collections.emptyList(),false,now).status.equals("WAITING"),"empty sync");
        check(Rotation.choose(f,Rotation.DEFAULTS,false).stream().noneMatch(x->x.kind.equals("session")),"classic excludes dashboard metadata");
        System.out.println("PASS dashboard projection, stale labels, breadth, privacy, alerts and classic compatibility");
    }
}
