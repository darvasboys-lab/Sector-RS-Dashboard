package in.trinity.pocket.large;
import java.time.*;
import java.util.*;
import org.json.*;
public final class AccountFacesTest {
    private static final Instant NOW=Instant.parse("2026-12-23T06:00:00Z");
    static void check(boolean b,String message){if(!b)throw new AssertionError(message);}
    static void near(double v,double wanted){check(Math.abs(v-wanted)<1e-7,"Expected "+wanted+", got "+v);}
    static JSONObject q(double p,double change,long age)throws Exception{return new JSONObject().put("price",p).put("changePct",change).put("quoteAt",NOW.minusSeconds(age).toString());}
    public static void main(String[] args)throws Exception{
        JSONObject a=new JSONObject("{inception:'2026-12-21',cash:6000,positions:[{symbol:'ABC',quantity:1,bought:'2026-12-21'}],marks:[{date:'2026-12-22',equity:15000}],transactions:[{type:'capital',date:'2026-12-21',amount:10000},{type:'deposit',date:'2026-12-23',amount:1000}],performance:{since:50,lastMove:5,curve:[{date:'2026-12-22',index:150}]}}");
        JSONObject live=new JSONObject().put("marketOpen",true).put("quotes",new JSONObject().put("ABC",q(116,16,20)));
        List<Portfolio.Face> faces=AccountFaces.account(a,live,NOW);
        near(faces.get(0).pct,10);near(faces.get(1).pct,65);
        live.getJSONObject("quotes").put("ABC",q(116,16,181));
        check(Double.isNaN(AccountFaces.account(a,live,NOW).get(0).pct),"stale quote suppressed with pending cash flow");
        a.put("transactions",new JSONArray("[{type:'capital',date:'2026-12-21',amount:10000}]"));
        live.put("marketOpen",false).getJSONObject("quotes").put("ABC",q(116,16,86400));
        faces=AccountFaces.account(a,live,NOW);near(faces.get(0).pct,5);near(faces.get(1).pct,50);
        live.getJSONObject("quotes").put("ABC",q(105,5,3600));
        faces=AccountFaces.account(a,live,NOW);near(faces.get(0).pct,10);near(faces.get(1).pct,65);
        check(faces.get(0).time.equals("10:30")&&faces.get(1).time.equals("10:30"),"after-hours newer closing quote updates TODAY and TOTAL");
        // A weekend/holiday with partial quotes must keep the verified last session's mark.
        Instant weekend=Instant.parse("2026-12-27T03:30:00Z");
        JSONObject closedLedger=new JSONObject("{inception:'2026-12-21',cash:1000,positions:[{symbol:'ABC',quantity:1,bought:'2026-12-21'}],marks:[{date:'2026-12-24',equity:12345}],transactions:[{type:'capital',date:'2026-12-21',amount:10000}],performance:{since:23.45,lastMove:2.5,curve:[{date:'2026-12-24',index:123.45}]}}");
        JSONObject partial=new JSONObject("{marketOpen:false,quotes:{}}");
        List<Portfolio.Face> weekendFaces=AccountFaces.account(closedLedger,partial,weekend);
        near(weekendFaces.get(0).pct,2.5);near(weekendFaces.get(1).pct,23.45);
        check(weekendFaces.get(0).time.equals("24 Dec")&&weekendFaces.get(1).time.equals("24 Dec"),"market holiday uses dated verified mark, not fabricated live data");
        JSONObject panel=new JSONObject("{date:'2026-12-22',verified:true,strategy:'trinity-v2-rs40-ema30-075',sessions:['2026-12-21','2026-12-22'],history:{ABC:[['2026-12-21',100,99,98],['2026-12-22',108,105,106]]},prices:{ABC:{fresh:true,close:108,ema20:105,ema30:106}}}");
        JSONObject update=new JSONObject("{state:'CURRENT',target:'2026-12-22',vault:'VERIFIED'}");
        check(AccountFaces.panelOk(panel,update,NOW),"verified panel");
        check(AccountFaces.signal(a.getJSONArray("positions").getJSONObject(0),panel).period==30,"permanent EMA30 threshold");
        live.put("marketOpen",true).getJSONObject("quotes").put("ABC",q(105,100.0*(105.0/108-1),30));
        faces=AccountFaces.health(a,live,panel,update,NOW);
        check(faces.size()==2&&faces.get(0).kind.equals("ema")&&faces.get(0).value().equals("EMA30 ↓"),"fresh live EMA30 break");
        check(faces.get(1).dots[0]==AccountFaces.RED&&faces.get(1).dots[1]==AccountFaces.GRAY,"health only actual holdings; empty slots grey");
        live.put("marketOpen",false).getJSONObject("quotes").put("ABC",q(105,100.0*(105.0/108-1),3600));
        faces=AccountFaces.health(a,live,panel,update,NOW);
        check(faces.size()==2&&faces.get(0).time.equals("10:30 CLOSE")&&faces.get(1).dots[0]==AccountFaces.RED&&faces.get(1).time.equals("10:30"),"after-hours newer closing quote updates HEALTH");
        live.put("marketOpen",true).getJSONObject("quotes").put("ABC",q(105,100.0*(105.0/108-1),181));
        faces=AccountFaces.health(a,live,panel,update,NOW);
        check(faces.size()==1&&faces.get(0).dots[0]==AccountFaces.GRAY,"stale EMA suppresses warning");
        panel.getJSONObject("history").getJSONArray("ABC").getJSONArray(1).put(3,109);
        faces=AccountFaces.health(a,live,panel,update,NOW);
        check(faces.size()==2&&faces.get(0).time.contains("CLOSE"),"verified close breakdown retained");
        update.put("vault","FAILED");
        check(AccountFaces.health(a,live,panel,update,NOW).size()==1,"unverified EMA suppressed");
        JSONArray breadth=new JSONArray("[{day:'2026-12-22',slot:'close',score:38,ema:[10,20,30,40],total:100,count:97,eligible:110,published:'2026-12-22T12:00:00Z'},{day:'2026-12-23',slot:'11:00',score:55,ema:[10,20,30,40],total:100,count:97,eligible:110,published:'2026-12-23T05:45:00Z'}]");
        check(AccountFaces.breadth(breadth,panel,NOW).value().equals("55.0%"),"current breadth snapshot");
        breadth.getJSONObject(1).put("count",50);
        check(AccountFaces.breadth(breadth,panel,NOW).value().equals("38.0%"),"coverage guard");
        JSONObject gift=new JSONObject().put("quotes",new JSONObject().put("INDEX:GIFTNIFTY",q(26000,.4,20).put("source","giftnifty.org")));
        check(AccountFaces.gift(gift,NOW).value().equals("+0.40%"),"GIFT");
        gift.getJSONObject("quotes").getJSONObject("INDEX:GIFTNIFTY").put("source","unverified");
        check(AccountFaces.gift(gift,NOW)==null,"GIFT provider guard");
        Portfolio.Face logo=new Portfolio.Face("Trinity",0,"","logo"), alert=new Portfolio.Face("ABC",-1,"","ema"), stock=new Portfolio.Face("DEF",2,"","holdings");
        List<Portfolio.Face> selected=Rotation.choose(Arrays.asList(logo,alert,stock),Rotation.DEFAULTS,false);
        check(selected.equals(Arrays.asList(alert,logo,alert,stock)),"alerts override normal rotation");
        check(Rotation.choose(Arrays.asList(logo,alert,stock),Collections.singleton("holdings"),false).equals(Collections.singletonList(stock)),"settings selection");
        check(Rotation.choose(Arrays.asList(logo,alert,stock),Rotation.DEFAULTS,true).isEmpty(),"privacy overrides alerts");
        check(Rotation.seconds(3)==3&&Rotation.seconds(5)==5&&Rotation.seconds(10)==10&&Rotation.seconds(1)==3,"interval validation");
        System.out.println("PASS cash-flow adjusted account returns, verified close, live EMA30, stale/verified guards, breadth coverage, GIFT, rotation, privacy");
    }
}
