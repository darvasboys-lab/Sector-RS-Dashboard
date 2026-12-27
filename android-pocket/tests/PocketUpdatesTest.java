package in.trinity.pocket.large;
import org.json.*;
public final class PocketUpdatesTest {
    static JSONObject release(int code,boolean draft,boolean pre,String url){
        return new JSONObject().put("tag_name","trinity-pocket-build-"+code).put("draft",draft)
          .put("prerelease",pre).put("assets",new JSONArray().put(new JSONObject().put("name",PocketUpdates.ASSET).put("browser_download_url",url)));
    }
    static String url(int code){return PocketUpdates.DOWNLOAD+"trinity-pocket-build-"+code+"/"+PocketUpdates.ASSET;}
    public static void main(String[] args){
        JSONArray list=new JSONArray().put(release(5,false,false,url(5))).put(release(8,false,false,"https://example.com/evil.apk"))
          .put(release(9,true,false,url(9))).put(release(10,false,true,url(10))).put(release(6,false,false,url(6))).put(release(7,false,false,url(7)));
        PocketUpdates.Candidate c=PocketUpdates.select(list,5);
        if(c==null||c.code!=7||!c.url.equals(url(7)))throw new AssertionError("latest verified release");
        if(PocketUpdates.select(list,7)!=null)throw new AssertionError("no downgrade");
        System.out.println("PASS: stable newer releases only, exact official asset, no downgrade");
    }
}
