package in.trinity.pocket.large;
import org.json.*;
import java.time.*;
import java.util.*;
public class PortfolioTest {
    static Instant now=Instant.parse("2026-12-23T06:00:00Z");
    static JSONObject quote(double price,double pct,long age) throws Exception {
        return new JSONObject().put("price",price).put("changePct",pct).put("quoteAt",now.minusSeconds(age).toString());
    }
    static void check(boolean ok){if(!ok)throw new AssertionError();}
    public static void main(String[] args)throws Exception{
        JSONObject ledger=new JSONObject("{positions:[{symbol:'A',quantity:2},{symbol:'B',quantity:1}],watchlist:['X'],sold:['Y'],ranked:['Z']}");
        Map<String,Long> held=Portfolio.held(ledger);
        check(held.size()==2&&held.get("A")==2&&held.get("B")==1);
        JSONObject quotes=new JSONObject().put("A",quote(110,10,10)).put("B",quote(285,-5,20)).put("X",quote(1000,99,0)).put("Y",quote(800,-8,0));
        JSONObject data=new JSONObject().put("marketOpen",true).put("quotes",quotes);
        List<Portfolio.Face> faces=Portfolio.compute(held,data,null,now);
        check(faces.size()==3&&faces.get(0).name.equals("A")&&faces.get(1).name.equals("B"));
        check(faces.get(2).pf&&Math.abs(faces.get(2).pct-1)<1e-8);
        check(faces.get(2).value().equals("+1.00%"));
        check(Portfolio.compute(Portfolio.held(new JSONObject("{positions:[]}")),data,null,now).isEmpty());
        JSONObject stalePanel=new JSONObject("{strategy:'trinity-v2-rs40-ema30-075',verified:true,date:'2026-12-22',history:{A:[['2026-12-21',100,99,98],['2026-12-22',105,101,100]]},prices:{A:{fresh:true,close:105,changePct:5}}}");
        JSONObject staleData=new JSONObject().put("marketOpen",true).put("quotes",new JSONObject().put("A",quote(110.25,10.25,10)));
        List<Portfolio.Face> fixed=Portfolio.compute(Portfolio.held(new JSONObject("{positions:[{symbol:'A',quantity:1}]}")),staleData,stalePanel,now);
        check(Math.abs(fixed.get(0).pct-5)<1e-8&&fixed.get(0).value().equals("+5.00%"));
        JSONObject splitData=new JSONObject().put("marketOpen",true).put("quotes",new JSONObject().put("A",quote(55,10,10)));
        List<Portfolio.Face> split=Portfolio.compute(Portfolio.held(new JSONObject("{positions:[{symbol:'A',quantity:1}]}")),splitData,stalePanel,now);
        check(Math.abs(split.get(0).pct-10)<1e-8);
        quotes.remove("A");
        faces=Portfolio.compute(held,data,null,now);
        check(Double.isNaN(faces.get(0).pct)&&Double.isNaN(faces.get(2).pct));
        quotes.put("A",quote(110,10,181));
        check(Double.isNaN(Portfolio.compute(held,data,null,now).get(2).pct));
        data.put("marketOpen",false);
        quotes.put("A",quote(110,10,86400));
        check(Double.isNaN(Portfolio.compute(held,data,null,now).get(2).pct));
        JSONObject panel=new JSONObject("{strategy:'trinity-v2-rs40-ema30-075',verified:true,date:'2026-12-23',prices:{A:{fresh:true,close:100,changePct:0},B:{fresh:true,close:200,changePct:0}}}");
        check(Portfolio.compute(held,data,panel,now).get(2).pct==0);
        panel.put("adjustedSymbols",new JSONArray().put("B"));
        check(Double.isNaN(Portfolio.compute(held,data,panel,now).get(2).pct));
        ledger.put("positions",new JSONArray("[{symbol:'A',quantity:1}]"));
        check(Portfolio.compute(Portfolio.held(ledger),data,null,now).size()==2);
        for(String url:new String[]{"http://trinity.test","https://abc@trinity.test","javascript:alert(1)"}){
            try{Portfolio.origin(url);throw new AssertionError();}catch(IllegalArgumentException ok){}
        }
        check(Portfolio.origin("https://trinity.test/#breadth").equals("https://trinity.test"));
        System.out.println("PASS holdings only, sold and watchlist excluded, PF weights, incomplete, stale, mixed sessions, verified close, stale prev-close guard, empty holdings, HTTPS");
    }
}
