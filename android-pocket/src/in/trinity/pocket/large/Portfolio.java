package in.trinity.pocket.large;
import java.time.*;
import java.time.format.DateTimeFormatter;
import java.net.URI;
import java.util.*;
import org.json.*;

final class Portfolio {
    static final ZoneId IST=ZoneId.of("Asia/Kolkata");
    static String origin(String input) {
        URI u=URI.create(input.trim());
        if (!"https".equalsIgnoreCase(u.getScheme()) || u.getHost()==null || u.getUserInfo()!=null ||
             u.getPort()>65535 || u.getPort()==0 || u.getRawAuthority().contains("@"))
            throw new IllegalArgumentException("Use an HTTPS Trinity URL");
        return "https://"+u.getRawAuthority();
    }
    static Map<String,Long> held(JSONObject ledger) throws Exception {
        JSONArray rows=ledger.getJSONArray("positions");
        if(rows.length()>3)throw new IllegalArgumentException();
        Map<String,Long> out=new LinkedHashMap<>();
        for(int i=0;i<rows.length();i++){
            JSONObject row=rows.getJSONObject(i);
            String s=row.getString("symbol");
            double qty=row.getDouble("quantity");
            if(!s.matches("[A-Z0-9][A-Z0-9&._-]{0,39}") || !Double.isFinite(qty) ||
                qty!=Math.floor(qty) || qty<=0 || qty>Integer.MAX_VALUE || out.containsKey(s))
                throw new IllegalArgumentException();
            out.put(s,(long)qty);
        }
        return out;
    }
    static final class Face {
        final String name, time, kind, display; final double pct; final boolean pf; final int[] dots;
        Face(String n,double x,String t,boolean p){this(n,x,t,p?"basket":"holdings",null,null);}
        Face(String n,double x,String t,String k){this(n,x,t,k,null,null);}
        Face(String n,double x,String t,String k,String d,int[] colors){name=n;pct=x;time=t;kind=k;display=d;dots=colors;pf="basket".equals(k)||"day".equals(k)||"overall".equals(k);}
        String value(){return display!=null?display:Double.isFinite(pct)?String.format(Locale.US,"%+.2f%%", Math.abs(pct)<.005?0:pct):"—";}
    }
    static double verifiedPct(JSONObject panel,String symbol,LocalDate quoteDate,double price,double pct){
        if(panel==null||quoteDate==null||!Double.isFinite(price)||price<=0||!Double.isFinite(pct)||pct<=-100)return pct;
        if(!panel.optBoolean("verified")||panel.optBoolean("preview")||panel.optBoolean("retained")
            ||!panel.optString("refreshIssue","").isEmpty()||!"trinity-v2-rs40-ema30-075".equals(panel.optString("strategy")))return pct;
        try{
            LocalDate pDate=LocalDate.parse(panel.getString("date"));
            if(!pDate.isBefore(quoteDate)||pDate.isBefore(quoteDate.minusDays(7)))return pct;
            JSONArray adj=panel.optJSONArray("adjustedSymbols");
            if(adj!=null)for(int k=0;k<adj.length();k++)if(symbol.equals(adj.optString(k)))return pct;
            JSONObject ps=panel.optJSONObject("prices"),p=ps==null?null:ps.optJSONObject(symbol);
            if(p==null||!p.optBoolean("fresh"))return pct;
            double pClose=p.optDouble("close");
            if(!Double.isFinite(pClose)||pClose<=0)return pct;
            double implied=price/(1+pct/100);
            if(Math.abs(implied/pClose-1)<=.01)return pct;
            JSONObject histMap=panel.optJSONObject("history");
            JSONArray hist=histMap==null?null:histMap.optJSONArray(symbol);
            if(hist==null)return pct;
            String pDateStr=pDate.toString();
            for(int i=0;i<hist.length();i++){
                JSONArray row=hist.optJSONArray(i);
                if(row==null||row.length()<2)continue;
                String d=row.optString(0,"");
                double c=row.optDouble(1);
                if(d.compareTo(pDateStr)<0&&Double.isFinite(c)&&c>0&&Math.abs(implied/c-1)<=.01){
                    return 100*(price/pClose-1);
                }
            }
        }catch(Exception ignored){}
        return pct;
    }
    static List<Face> compute(Map<String,Long> held,JSONObject response,JSONObject panel,Instant now)throws Exception {
        boolean open=response.getBoolean("marketOpen");
        JSONObject qs=response.getJSONObject("quotes");
        LocalDate today=now.atZone(IST).toLocalDate(), date=null;
        JSONObject prices=null;
        if(!open && panel!=null && panel.optBoolean("verified") && !panel.optBoolean("preview")
                && !panel.optBoolean("retained") && panel.optString("refreshIssue","").isEmpty()
                && "trinity-v2-rs40-ema30-075".equals(panel.optString("strategy"))){
            LocalDate d=LocalDate.parse(panel.getString("date"));
            if(!d.isAfter(today)&&!d.isBefore(today.minusDays(7))) {
                date=d; prices=panel.getJSONObject("prices");
            }
        }
        Map<String,Instant> times=new HashMap<>();
        for(String s:held.keySet()){
            JSONObject q=qs.optJSONObject(s);
            if(q==null)continue;
            try {
                Instant t=OffsetDateTime.parse(q.getString("quoteAt")).toInstant();
                LocalDate d=t.atZone(IST).toLocalDate();
                long age=now.getEpochSecond()-t.getEpochSecond();
                if(age < -5 || age>(open?180:604800) || (open&&!d.equals(today)))continue;
                times.put(s,t);
                if(date==null||date.isBefore(d)){date=d;prices=null;}
            } catch(Exception ignored){}
        }
        String stamp=date==null?"Waiting":date.format(DateTimeFormatter.ofPattern("d MMM",Locale.ENGLISH));
        List<Face> result=new ArrayList<>();
        double sum=0,base=0;boolean complete=true;
        Instant oldest=null;
        for(Map.Entry<String,Long> pos:held.entrySet()){
            String s=pos.getKey();
            double price=Double.NaN, pct=Double.NaN;
            Instant t=times.get(s);
            String label=stamp;
            if(prices!=null){
                JSONObject p=prices.optJSONObject(s);
                JSONArray adjusted=panel.optJSONArray("adjustedSymbols");
                boolean blocked=false;
                if(adjusted!=null)for(int k=0;k<adjusted.length();k++)if(s.equals(adjusted.optString(k)))blocked=true;
                if(!blocked && p!=null && p.optBoolean("fresh")){
                    price=p.optDouble("close");pct=p.optDouble("changePct");
                }
            } else if(t!=null && t.atZone(IST).toLocalDate().equals(date)){
                JSONObject q=qs.getJSONObject(s);
                price=q.optDouble("price");pct=verifiedPct(panel,s,date,price,q.optDouble("changePct"));
                if(oldest==null||t.isBefore(oldest))oldest=t;
                label=quoteStamp(t,today);
            }
            if(!Double.isFinite(price)||price<=0||!Double.isFinite(pct)||pct<=-100){
                complete=false;pct=Double.NaN;label="Waiting";
            } else {
                double value=price*pos.getValue();
                sum+=value;base+=value/(1+pct/100);
            }
            result.add(new Face(s,pct,label,false));
        }
        if(!held.isEmpty())result.add(new Face("PF",complete&&base>0?100*(sum/base-1):Double.NaN,
                !complete?"Waiting":oldest==null?stamp:quoteStamp(oldest,today),true));
        return result;
    }
    static String quoteStamp(Instant t,LocalDate today){
        ZonedDateTime local=t.atZone(IST);
        return local.format(DateTimeFormatter.ofPattern(local.toLocalDate().equals(today)?"HH:mm":"d MMM",Locale.ENGLISH));
    }
}
