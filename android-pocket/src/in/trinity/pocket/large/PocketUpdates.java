package in.trinity.pocket.large;

import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.regex.*;
import org.json.*;

/** Read-only release discovery; never sends account credentials or installs software. */
final class PocketUpdates {
    static final String REPO="darvasboys-lab/Sector-RS-Dashboard";
    static final String API="https://api.github.com/repos/"+REPO+"/releases?per_page=30";
    static final String DOWNLOAD="https://github.com/"+REPO+"/releases/download/";
    static final String ASSET="Trinity-Pocket.apk";
    static final Pattern TAG=Pattern.compile("trinity-pocket-build-([1-9][0-9]{0,8})");
    static final class Candidate {
        final int code;final String url;
        Candidate(int code,String url){this.code=code;this.url=url;}
    }
    static Candidate select(JSONArray releases,int installed){
        Candidate best=null;
        for(int i=0;i<releases.length();i++){
            JSONObject r=releases.optJSONObject(i);
            if(r==null||r.optBoolean("draft",true)||r.optBoolean("prerelease",true))continue;
            String tag=r.optString("tag_name","");
            Matcher m=TAG.matcher(tag);if(!m.matches())continue;
            int code=Integer.parseInt(m.group(1));
            if(code<=installed||(best!=null&&code<=best.code))continue;
            JSONArray assets=r.optJSONArray("assets");if(assets==null)continue;
            String expected=DOWNLOAD+tag+"/"+ASSET;
            for(int a=0;a<assets.length();a++){
                JSONObject item=assets.optJSONObject(a);
                if(item!=null&&ASSET.equals(item.optString("name"))&&expected.equals(item.optString("browser_download_url"))){
                    best=new Candidate(code,expected);break;
                }
            }
        }
        return best;
    }
    static Candidate check(int installed)throws IOException,JSONException{
        HttpURLConnection c=(HttpURLConnection)new URL(API).openConnection();
        c.setConnectTimeout(8000);c.setReadTimeout(8000);c.setInstanceFollowRedirects(false);
        c.setRequestProperty("Accept","application/vnd.github+json");
        c.setRequestProperty("User-Agent","Trinity-Pocket");
        try{
            if(c.getResponseCode()!=200)throw new IOException("Release check unavailable");
            try(InputStream in=c.getInputStream();ByteArrayOutputStream out=new ByteArrayOutputStream()){
                byte[] buf=new byte[8192];int n;
                while((n=in.read(buf))!=-1){
                    if(out.size()+n>2_000_000)throw new IOException("Release list too large");
                    out.write(buf,0,n);
                }
                return select(new JSONArray(new String(out.toByteArray(),StandardCharsets.UTF_8)),installed);
            }
        }finally{c.disconnect();}
    }
}
