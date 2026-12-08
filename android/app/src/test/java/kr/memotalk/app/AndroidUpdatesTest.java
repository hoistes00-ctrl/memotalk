package kr.memotalk.app;

import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;

import static org.junit.Assert.*;

public class AndroidUpdatesTest {
    private static JSONObject entry(String version, String extension, boolean preview) throws Exception {
        String tag="modutalk-v"+version;
        String name="Modutalk-Android-"+version+extension;
        return new JSONObject().put("tag_name",tag).put("draft",false).put("prerelease",preview)
            .put("assets",new JSONArray().put(new JSONObject().put("name",name).put("size",100)
                .put("browser_download_url","https://github.com/hoistes00-ctrl/memotalk/releases/download/"+tag+"/"+name)
                .put("digest","sha256:"+"a".repeat(64))));
    }

    @Test public void selectsOnlyNewestStableAndroidInstaller() throws Exception {
        JSONArray feed=new JSONArray().put(entry("17.5.10",".apk",false))
            .put(entry("17.5.11",".exe",false)).put(entry("17.5.8",".apk",false)).put(entry("17.5.12",".apk",true));
        assertEquals("17.5.10",AndroidUpdates.select(feed).getString("version"));
    }

    @Test public void rejectsWrongUrlDigestDraftAndOversize() throws Exception {
        JSONObject badUrl=entry("17.5.8",".apk",false),badDigest=entry("17.5.9",".apk",false),big=entry("17.5.10",".apk",false);
        badUrl.getJSONArray("assets").getJSONObject(0).put("browser_download_url","https://example.invalid/file.apk");
        badDigest.getJSONArray("assets").getJSONObject(0).put("digest","");
        big.getJSONArray("assets").getJSONObject(0).put("size",128*1024*1024);
        JSONObject draft=entry("17.5.11",".apk",false).put("draft",true);
        assertNull(AndroidUpdates.select(new JSONArray().put(badUrl).put(badDigest).put(big).put(draft)));
    }
}
