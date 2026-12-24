package in.trinity.pocket.large;
import java.time.*;
import java.time.format.DateTimeFormatter;
import java.util.*;
import org.json.*;

/** Read-only projection of the same ledger and confirmed EMA inputs used by Trinity. */
final class AccountFaces {
    static final ZoneId IST=Portfolio.IST;
    static final int GREEN=0xff62e7ad,RED=0xffff7185,GRAY=0xff8796a8;
    static boolean positive(double x){return Double.isFinite(x)&&x>0;}
    static boolean validPct(double x){return Double.isFinite(x)&&x>=-100;}
    static LocalDate day(Instant t){return t.atZone(IST).toLocalDate();}
    static String dateLabel(String d){return LocalDate.parse(d).format(DateTimeFormatter.ofPattern("d MMM",Locale.ENGLISH));}
    static boolean recent(String d,Instant now,int days){
        try{long age=java.time.temporal.ChronoUnit.DAYS.between(LocalDate.parse(d),day(now));return age>=0&&age<=days;}catch(Exception e){return false;}
    }
    static Instant time(JSONObject q,Instant now,long max){
        try{
            Instant at=OffsetDateTime.parse(q.getString("quoteAt")).toInstant();
            long age=Duration.between(at,now).getSeconds();return age>=-5&&age<=max?at:null;
        }catch(Exception e){return null;}
    }
    static boolean panelOk(JSONObject panel,JSONObject update,Instant now){
        return panel!=null&&update!=null&&panel.optBoolean("verified")&&!panel.optBoolean("retained")&&!panel.optBoolean("preview")&&!panel.optBoolean("prelaunch")
            &&panel.optString("refreshIssue","").isEmpty()&&"trinity-v2-rs40-ema30-075".equals(panel.optString("strategy"))
            &&"VERIFIED".equals(update.optString("vault"))&&"CURRENT".equals(update.optString("state"))&&panel.optString("date").equals(update.optString("target",panel.optString("date")))
            &&recent(panel.optString("date"),now,7);
    }
    static List<Portfolio.Face> account(JSONObject ledger,JSONObject response,Instant now)throws Exception{
        double daily=Double.NaN,total=Double.NaN;
        String stamp="Waiting";
        JSONArray marks=ledger.optJSONArray("marks"),tx=ledger.optJSONArray("transactions");
        JSONObject perf=ledger.optJSONObject("performance");
        String today=day(now).toString(),inception=ledger.optString("inception","");
        JSONObject last=marks!=null&&marks.length()>0?marks.getJSONObject(marks.length()-1):null;
        String prior=last==null?inception:last.optString("date");
        if(last!=null&&perf!=null&&recent(prior,now,7)){
            boolean pending=false;
            if(tx!=null)for(int i=0;i<tx.length();i++)if(tx.getJSONObject(i).optString("date").compareTo(prior)>0)pending=true;
            JSONArray curve=perf.optJSONArray("curve");
            if(!pending&&curve!=null&&curve.length()>0&&prior.equals(curve.getJSONObject(curve.length()-1).optString("date"))){
                daily=perf.optDouble("lastMove");total=perf.optDouble("since");stamp=dateLabel(prior);
            }
        }
        // Same start-of-day cash-flow chaining as trinity_v2_ledger.cagrSnapshot.
        boolean open=response.optBoolean("marketOpen");
        if(!response.has("error")&&tx!=null&&!inception.isEmpty()&&recent(prior,now,7)){
            double equity=ledger.optDouble("cash"),base=last==null?0:last.optDouble("equity");
            boolean good=Double.isFinite(equity)&&equity>=0;
            Instant oldest=null; JSONObject qs=response.optJSONObject("quotes");
            JSONArray positions=ledger.getJSONArray("positions");
            String quoteDay=open?today:null;
            if(!open&&positions.length()==0)good=false;
            for(int i=0;good&&i<positions.length();i++){
                JSONObject p=positions.getJSONObject(i),q=qs==null?null:qs.optJSONObject(p.getString("symbol"));
                Instant at=time(q,now,open?180:604800);
                double price=q==null?Double.NaN:q.optDouble("price");
                if(at==null||!positive(price)){good=false;break;}
                String d=day(at).toString();
                if(open?!d.equals(today):(quoteDay!=null&&!quoteDay.equals(d))){good=false;break;}
                quoteDay=d;
                equity+=p.getLong("quantity")*Math.round(price*100);
                if(oldest==null||at.isBefore(oldest))oldest=at;
            }
            if(good&&(quoteDay==null||!recent(quoteDay,now,7)||(last==null?quoteDay.compareTo(prior)<0:quoteDay.compareTo(prior)<=0)))good=false;
            for(int i=0;good&&i<tx.length();i++){
                JSONObject t=tx.getJSONObject(i);String d=t.optString("date"),type=t.optString("type");
                if(d.compareTo(quoteDay)>0){good=false;break;}
                if(!Arrays.asList("capital","deposit","withdraw").contains(type))continue;
                double amount=t.optDouble("amount")*("withdraw".equals(type)?-1:1);
                if(last==null&&d.compareTo(inception)<=0)base+=amount;
                else if(d.compareTo(prior)>0){if(!quoteDay.equals(d))good=false;base+=amount;}
            }
            double index=last==null?1:perf==null?Double.NaN:1+perf.optDouble("since")/100;
            if(good&&positive(base)&&Double.isFinite(equity)&&equity>=0){
                daily=100*(equity/base-1);total=Double.isFinite(index)&&index>=0?100*(index*equity/base-1):Double.NaN;
                stamp=oldest==null?"Today":Portfolio.quoteStamp(oldest,day(now));
            }
        }
        return Arrays.asList(new Portfolio.Face("TODAY",validPct(daily)?daily:Double.NaN,stamp,"day"),
            new Portfolio.Face("TOTAL",validPct(total)?total:Double.NaN,stamp,"overall"));
    }
    static Portfolio.Face breadth(JSONArray rows,JSONObject panel,Instant now){
        JSONObject best=null;String sort="";
        if(rows!=null&&panel!=null&&recent(panel.optString("date"),now,7))for(int i=0;i<rows.length();i++){
            JSONObject r=rows.optJSONObject(i);if(r==null)continue;
            String d=r.optString("day"),slot=r.optString("slot");
            double score=r.optDouble("score"),count=r.optDouble("count"),n=r.optDouble("total");
            if(!recent(d,now,7)||d.compareTo(panel.optString("date"))<0||(!"close".equals(slot)&&!d.equals(day(now).toString()))
               ||!Arrays.asList("11:00","15:20","close").contains(slot)||!(score>=0&&score<=100&&n>0&&count>=n*.95&&count<=n&&r.optDouble("eligible")>=n))continue;
            JSONArray ema=r.optJSONArray("ema");boolean good=ema!=null&&ema.length()==4;
            if(good)for(int k=0;k<4;k++){double v=ema.optDouble(k);if(!(v>=0&&v<=100))good=false;}
            if(!good)continue;
            try{if(Instant.parse(r.getString("published")).isAfter(now.plusSeconds(60)))continue;}catch(Exception e){continue;}
            String key=d+slot;if(key.compareTo(sort)>0){best=r;sort=key;}
        }
        if(best==null)return new Portfolio.Face("BREADTH",Double.NaN,"Waiting","breadth");
        double score=best.optDouble("score");
        return new Portfolio.Face("BREADTH",0,dateLabel(best.optString("day"))+" "+("close".equals(best.optString("slot"))?"Close":best.optString("slot")),"breadth",String.format(Locale.US,"%.1f%%",score),null);
    }
    static Portfolio.Face gift(JSONObject response,Instant now){
        JSONObject q=response==null?null:response.optJSONObject("quotes");q=q==null?null:q.optJSONObject("INDEX:GIFTNIFTY");
        Instant at=time(q,now,4*86400);
        if(at==null||!positive(q.optDouble("price"))||!Double.isFinite(q.optDouble("changePct"))
          ||!Arrays.asList("giftnifty.org","giftcitynifty.com").contains(q.optString("source")))return null;
        return new Portfolio.Face("GIFT NIFTY",q.optDouble("changePct"),Portfolio.quoteStamp(at,day(now)),"gift");
    }
    static boolean adjusted(JSONObject panel,String symbol){
        JSONArray a=panel.optJSONArray("adjustedSymbols");if(a!=null)for(int i=0;i<a.length();i++)if(symbol.equals(a.optString(i)))return true;
        return false;
    }
    static final class Signal{int period;String breakDate;Signal(int p,String d){period=p;breakDate=d;}}
    // Mirrors trinity_v2_signal.js: 7.5% verified closing gain permanently switches to EMA30;
    // first verified closing break is retained even after recovery.
    static Signal signal(JSONObject h,JSONObject panel)throws Exception{
        String symbol=h.getString("symbol"),bought=h.getString("bought"),end=panel.getString("date");
        JSONObject p=panel.getJSONObject("prices").optJSONObject(symbol);
        if(p==null||!p.optBoolean("fresh")||adjusted(panel,symbol)||end.compareTo(bought)<0)return null;
        JSONArray sessions=panel.getJSONArray("sessions"),history=panel.getJSONObject("history").optJSONArray(symbol);
        if(history==null)return null;
        Map<String,JSONArray> rows=new HashMap<>();
        for(int i=0;i<history.length();i++){JSONArray r=history.getJSONArray(i);rows.put(r.getString(0),r);}
        List<String> dates=new ArrayList<>();
        for(int i=0;i<sessions.length();i++){String d=sessions.getString(i);if(d.compareTo(bought)>=0&&d.compareTo(end)<=0)dates.add(d);}
        JSONObject legacy=panel.optJSONObject("legacyPurchaseHistory");
        if("2026-12-11".equals(bought)&&!dates.isEmpty()&&"2026-12-14".equals(dates.get(0))&&legacy!=null&&bought.equals(legacy.optString("date"))&&"checksum-verified point-in-time vault".equals(legacy.optString("source"))){
            JSONObject m=legacy.optJSONObject("marks");JSONArray v=m==null?null:m.optJSONArray(symbol);
            if(v!=null&&v.length()==3&&positive(v.optDouble(0))&&positive(v.optDouble(1))&&(v.isNull(2)||positive(v.optDouble(2)))){
                dates.add(0,bought);rows.put(bought,new JSONArray().put(bought).put(v.get(0)).put(v.get(1)).put(v.get(2)));
            }
        }
        if(dates.isEmpty()||!bought.equals(dates.get(0))||!end.equals(dates.get(dates.size()-1)))return null;
        int period=20;double entry=Double.NaN;
        for(String d:dates){
            JSONArray r=rows.get(d);if(r==null||r.length()!=4)return null;
            double v=r.optDouble(1),e20=r.optDouble(2),e30=r.optDouble(3);
            if(!positive(v)||!positive(e20)||(!positive(e30)&&!(d.equals(bought)&&"2026-12-11".equals(d)&&r.isNull(3))))return null;
            if(!positive(entry))entry=v;
            if(period==20&&v>=entry*1.075)period=30;
            if(v<(period==30?e30:e20))return new Signal(period,d);
        }
        return new Signal(period,null);
    }
    static List<Portfolio.Face> health(JSONObject ledger,JSONObject quotes,JSONObject panel,JSONObject update,Instant now)throws Exception{
        List<Portfolio.Face> out=new ArrayList<>();
        JSONArray held=ledger.getJSONArray("positions");int[] dots={GRAY,GRAY,GRAY};
        boolean usable=panelOk(panel,update,now),open=quotes.optBoolean("marketOpen");
        String pDate=usable?panel.optString("date"):"",stamp=usable?dateLabel(pDate):"Waiting";
        JSONObject map=quotes.optJSONObject("quotes");
        for(int i=0;i<held.length()&&i<3;i++){
            if(!usable)continue;
            JSONObject h=held.getJSONObject(i);String s=h.getString("symbol");
            Signal sig;
            try{sig=signal(h,panel);}catch(Exception e){continue;}
            if(sig==null)continue;
            if(sig.breakDate!=null){
                dots[i]=RED;out.add(new Portfolio.Face(s,-1,dateLabel(sig.breakDate)+" CLOSE","ema","EMA"+sig.period+" ↓",null));continue;
            }
            JSONObject p=panel.getJSONObject("prices").getJSONObject(s);
            JSONObject q=map==null?null:map.optJSONObject(s);
            Instant at=time(q,now,open?180:604800);
            if(!open){
                if(at==null||day(at).toString().compareTo(pDate)<=0){dots[i]=GREEN;continue;}
            }else if(at==null||!day(at).equals(day(now))||pDate.compareTo(day(now).toString())>=0)continue;
            double v=q.optDouble("price"),delta=Portfolio.verifiedPct(panel,s,day(at),v,q.optDouble("changePct")),close=p.optDouble("close"),base=p.optDouble("ema"+sig.period);
            if(!positive(v)||!positive(base)||!positive(close)||!Double.isFinite(delta)||delta<=-100||Math.abs(v/(1+delta/100)/close-1)>.01)continue;
            double ema=base+(2.0/(sig.period+1))*(v-base);
            dots[i]=v<=ema?RED:GREEN;stamp=Portfolio.quoteStamp(at,day(now));
            if(v<=ema)out.add(new Portfolio.Face(s,-1,stamp+(open?" LIVE":" CLOSE"),"ema","EMA"+sig.period+" ↓",null));
        }
        out.add(new Portfolio.Face("HEALTH",0,stamp,"health","",dots));
        return out;
    }
}
