package kr.memotalk.app;

import android.content.Context;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.net.ConnectivityManager;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Arrays;
import java.util.Locale;
import javax.net.ssl.HttpsURLConnection;

final class AndroidUpdates {
    private static final String API="https://api.github.com/repos/hoistes00-ctrl/memotalk/releases";
    private static final String ASSETS="https://github.com/hoistes00-ctrl/memotalk/releases/download/";
    static final String APK="verified-update.apk";
    private static final int APK_LIMIT=64*1024*1024;
    private final Context app;
    AndroidUpdates(Context app) { this.app=app; }
    private PackageInfo installed() throws Exception {
        return app.getPackageManager().getPackageInfo(app.getPackageName(),PackageManager.GET_SIGNATURES);
    }
    String version() {
        try { return installed().versionName; } catch(Exception error) { return ""; }
    }
    private static boolean validVersion(String v) { return v.matches("[0-9]{1,6}\\.[0-9]{1,6}\\.[0-9]{1,6}"); }
    private static int compare(String a,String b) {
        String[] x=a.split("\\."),y=b.split("\\.");
        for(int i=0;i<3;i++){int d=Integer.compare(Integer.parseInt(x[i]),Integer.parseInt(y[i]));if(d!=0)return d;}
        return 0;
    }
    static HttpsURLConnection connect(URL url,String accept) throws Exception {
        HttpsURLConnection c=(HttpsURLConnection)url.openConnection();
        c.setInstanceFollowRedirects(false);c.setConnectTimeout(5000);c.setReadTimeout(5000);
        c.setRequestProperty("Accept",accept);c.setRequestProperty("User-Agent","Modutalk-Android");
        return c;
    }
    private static String readFeed(int page) throws Exception {
        HttpsURLConnection c=connect(new URL(API+"?per_page=30&page="+page),"application/vnd.github+json");
        try {
            if(c.getResponseCode()!=200)throw new Exception("release_http_"+c.getResponseCode());
            try(InputStream in=c.getInputStream();ByteArrayOutputStream out=new ByteArrayOutputStream()){
                byte[] buf=new byte[8192];int n;while((n=in.read(buf))!=-1){if(out.size()+n>4*1024*1024)throw new Exception("release_size");out.write(buf,0,n);}
                return new String(out.toByteArray(),StandardCharsets.UTF_8);
            }
        } finally { c.disconnect(); }
    }
    JSONObject latest() throws Exception {
        JSONObject best=null;
        for(int page=1;page<=3;page++){
            JSONArray feed=new JSONArray(readFeed(page));
            JSONObject candidate=select(feed);
            if(candidate!=null&&(best==null||compare(candidate.getString("version"),best.getString("version"))>0))best=candidate;
            if(feed.length()<30)break;
        }
        if(best==null)throw new Exception("no_android_release");
        return best;
    }
    static JSONObject select(JSONArray feed) throws Exception {
        JSONObject best=null;
        for(int i=0;i<feed.length();i++){
            JSONObject rel=feed.optJSONObject(i);if(rel==null||rel.optBoolean("draft",true)||rel.optBoolean("prerelease",true))continue;
            String tag=rel.optString("tag_name");
            if(!tag.startsWith("modutalk-v"))continue;
            String v=tag.substring(10);
            if(!validVersion(v)||best!=null&&compare(v,best.getString("version"))<=0)continue;
            JSONArray assets=rel.optJSONArray("assets");if(assets==null)continue;
            String name="Modutalk-Android-"+v+".apk",url=ASSETS+tag+"/"+name;
            for(int j=0;j<assets.length();j++){
                JSONObject a=assets.optJSONObject(j);if(a==null)continue;
                String digest=a.optString("digest");long size=a.optLong("size");
                if(name.equals(a.optString("name"))&&url.equals(a.optString("browser_download_url"))&&size>0&&size<=APK_LIMIT&&digest.matches("sha256:[0-9a-f]{64}")){
                    best=new JSONObject().put("version",v).put("tag",tag).put("url",url).put("size",size).put("digest",digest);
                    break;
                }
            }
        }
        return best;
    }
    JSONObject check(boolean autoDownload) throws Exception {
        JSONObject remote=latest().put("installed",version()).put("ready",false);
        if(!validVersion(remote.getString("installed")))throw new Exception("local_version_unknown");
        if(compare(remote.getString("version"),remote.getString("installed"))<=0)return remote;
        File file=new File(app.getCacheDir(),APK);
        try {
            if(!ready(file,remote)&&autoDownload&&unmetered())download(file,remote);
            remote.put("ready",ready(file,remote));
        } catch(Exception error) { remote.put("downloadError",true); }
        return remote;
    }
    File prepare(String version) throws Exception {
        JSONObject release=latest();
        if(!version.equals(release.getString("version"))||compare(version,installed().versionName)<=0)
            throw new Exception("version_changed");
        File apk=new File(app.getCacheDir(),APK);
        if(!ready(apk,release))download(apk,release);
        if(!ready(apk,release))throw new Exception("apk_unverified");
        return apk;
    }
    private boolean unmetered(){
        ConnectivityManager manager=(ConnectivityManager)app.getSystemService(Context.CONNECTIVITY_SERVICE);
        return manager!=null&&manager.getActiveNetwork()!=null&&!manager.isActiveNetworkMetered();
    }
    private static String hex(byte[] bytes){
        StringBuilder s=new StringBuilder();for(byte b:bytes)s.append(String.format(Locale.ROOT,"%02x",b&255));return s.toString();
    }
    private static boolean hashMatches(File file,JSONObject release) throws Exception {
        if(!file.isFile()||file.length()!=release.getLong("size"))return false;
        MessageDigest sha=MessageDigest.getInstance("SHA-256");
        try(InputStream in=new java.io.FileInputStream(file)){
            byte[] b=new byte[32768];int n;while((n=in.read(b))!=-1)sha.update(b,0,n);
        }
        return ("sha256:"+hex(sha.digest())).equals(release.getString("digest"));
    }
    private static long versionCode(PackageInfo p) { return android.os.Build.VERSION.SDK_INT>=28?p.getLongVersionCode():p.versionCode; }
    private boolean ready(File file,JSONObject release) throws Exception {
        if(!hashMatches(file,release))return false;
        PackageInfo current=installed();
        PackageInfo next=app.getPackageManager().getPackageArchiveInfo(file.getAbsolutePath(),PackageManager.GET_SIGNATURES);
        return next!=null&&current.packageName.equals(next.packageName)&&release.getString("version").equals(next.versionName)
            &&versionCode(next)>versionCode(current)
            &&current.signatures!=null&&current.signatures.length>0&&Arrays.equals(next.signatures,current.signatures);
    }
    private void download(File file,JSONObject release) throws Exception {
        URL url=new URL(release.getString("url"));
        File temp=File.createTempFile("modutalk-update-",".apk",app.getCacheDir());
        try {
            for(int i=0;i<5;i++){
                String host=url.getHost();
                if(!"https".equals(url.getProtocol())||!(host.equals("github.com")||host.equals("release-assets.githubusercontent.com")||host.equals("objects.githubusercontent.com")))throw new Exception("apk_host");
                HttpsURLConnection c=connect(url,"application/octet-stream");
                try {
                    int status=c.getResponseCode();
                    if(status>=300&&status<400){
                        String location=c.getHeaderField("Location");if(location==null)throw new Exception("apk_redirect");
                        url=new URL(url,location);continue;
                    }
                    if(status!=200)throw new Exception("apk_http_"+status);
                    long limit=release.getLong("size"),total=0;
                    try(InputStream in=c.getInputStream();FileOutputStream out=new FileOutputStream(temp)){
                        byte[] b=new byte[32768];int n;
                        while((n=in.read(b))!=-1){total+=n;if(total>limit)throw new Exception("apk_size");out.write(b,0,n);}
                    }
                    if(!ready(temp,release))throw new Exception("apk_identity");
                    if(!temp.renameTo(file))throw new Exception("apk_cache");
                    return;
                } finally { c.disconnect(); }
            }
            throw new Exception("apk_redirects");
        } finally { temp.delete(); }
    }
}
