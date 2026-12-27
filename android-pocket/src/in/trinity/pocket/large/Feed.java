package in.trinity.pocket.large;
import android.content.*;
import android.webkit.CookieManager;
import java.io.*;
import java.net.*;
import javax.net.ssl.HttpsURLConnection;
import java.nio.charset.StandardCharsets;
import java.time.*;
import java.util.*;
import org.json.*;

final class Feed {
    static SharedPreferences prefs(Context c){return c.getSharedPreferences("pocket",0);}
    static String server(Context c){return prefs(c).getString("server","");}
    static final class SignIn extends IOException {}
    private final String origin,cookie;
    private String csrf;
    Feed(String site)throws Exception{
        if(site.isEmpty())throw new SignIn();
        origin=Portfolio.origin(site);
        String jar=CookieManager.getInstance().getCookie(origin+"/"),token=null;
        if(jar!=null)for(String part:jar.split(";"))if(part.trim().matches("__Host-trinity=[a-zA-Z0-9_-]{43}"))token=part.trim();
        if(token==null)throw new SignIn();
        cookie=token;
    }
    private String get(String path)throws Exception{
        HttpsURLConnection http=(HttpsURLConnection)new URL(origin+path).openConnection();
        try{
            http.setInstanceFollowRedirects(false);
            http.setUseCaches(false);
            http.setConnectTimeout(7000);http.setReadTimeout(20000);
            http.setRequestProperty("Cookie",cookie);
            http.setRequestProperty("Sec-Fetch-Site","same-origin");
            http.setRequestProperty("Origin",origin);
            http.setRequestProperty("X-Trinity-Action","ledger-v2");
            if(path.endsWith("/ledger"))http.setRequestProperty("X-Trinity-CSRF",csrf);
            int code=http.getResponseCode();
            if(code==401||code==403||code==302)throw new SignIn();
            if(code!=200)throw new IOException();
            try(InputStream stream=http.getInputStream(); ByteArrayOutputStream out=new ByteArrayOutputStream()){
                byte[] buf=new byte[8192];int n;
                while((n=stream.read(buf))!=-1){
                    if(out.size()+n>12*1024*1024)throw new IOException();
                    out.write(buf,0,n);
                }
                return out.toString("UTF-8").trim();
            }
        }finally{http.disconnect();}
    }
    private JSONObject script(String path,String variable)throws Exception{
        String body=get(path);
        String prefix="window."+variable;
        int eq=body.indexOf('=');
        if(eq<0||!body.substring(0,eq).trim().equals(prefix))throw new IOException("Unexpected snapshot");
        return new JSONObject(body.substring(eq+1,body.lastIndexOf('}')+1));
    }
    private JSONObject optionalScript(String path,String variable)throws Exception{
        try{return script(path,variable);}catch(SignIn e){throw e;}catch(Exception e){return null;}
    }
    List<Portfolio.Face> read()throws Exception{
        JSONObject account=new JSONObject(get("/api/trinity-v2/auth/session"));
        if(!account.optBoolean("authenticated")||!"aman".equals(account.optString("user")))throw new SignIn();
        csrf=account.getString("csrf");
        JSONObject ledger=new JSONObject(get("/api/trinity-v2/ledger"));
        Map<String,Long> held=Portfolio.held(ledger);
        String encoded=URLEncoder.encode(held.isEmpty()?"INDEX:NIFTY50":String.join(",",held.keySet()),"UTF-8");
        JSONObject quotes=new JSONObject(get("/api/free-quotes?symbols="+encoded));
        JSONObject panel=optionalScript("/trinity_v2_panel_data.js","STRATEGY_G_PANEL_DATA");
        JSONObject update=optionalScript("/dashboard_update_status.js","DASHBOARD_UPDATE_STATUS");
        JSONArray breadth=null;
        try{breadth=new JSONArray(get("/breadth-snapshots.json"));}catch(SignIn e){throw e;}catch(Exception ignored){}
        JSONObject gift=null;
        if(!quotes.getBoolean("marketOpen")){
            try{gift=new JSONObject(get("/api/free-quotes?symbols=INDEX%3AGIFTNIFTY"));}catch(SignIn e){throw e;}catch(Exception ignored){}
        }
        Instant now=Instant.now();
        List<Portfolio.Face> result=new ArrayList<>();
        result.add(new Portfolio.Face("Trinity",0,"","logo"));
        List<Portfolio.Face> summary=AccountFaces.account(ledger,quotes,now);
        result.add(summary.get(0));
        List<Portfolio.Face> holdings=Portfolio.compute(held,quotes,AccountFaces.panelOk(panel,update,now)?panel:null,now);
        for(Portfolio.Face f:holdings)if(!f.pf)result.add(f);
        result.add(AccountFaces.breadth(breadth,panel,now));
        result.addAll(AccountFaces.health(ledger,quotes,panel,update,now));
        result.add(summary.get(1));
        Portfolio.Face future=AccountFaces.gift(gift,now);
        if(future!=null)result.add(future);
        for(Portfolio.Face f:holdings)if(f.pf)result.add(f);
        result.add(new Portfolio.Face("Session",Double.NaN,now.toString(),"session",quotes.optBoolean("marketOpen")?"OPEN":"CLOSED",null));
        return result;
    }
}
