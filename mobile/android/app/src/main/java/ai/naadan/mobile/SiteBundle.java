package ai.naadan.mobile;

import android.content.Context;
import org.json.JSONObject;
import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;

/** Exactly three bounded UTF-8 assets. Neither keys nor intent extras are paths. */
final class SiteBundle {
    static final int TOTAL_LIMIT = 300000;
    final String siteId, versionId;
    final Map<String, byte[]> files = new LinkedHashMap<>();
    SiteBundle(JSONObject body) throws IOException {
        siteId = body.optString("site_id"); versionId = body.optString("version_id");
        if (!uuid(siteId) || !uuid(versionId)) throw new IOException("The website version identifier is invalid.");
        JSONObject assets = body.optJSONObject("files");
        if (assets == null || assets.length() != 3) throw new IOException("The website must contain three local files.");
        int total = 0;
        for (String name : new String[]{"index.html", "style.css", "app.js"}) {
            if (!(assets.opt(name) instanceof String)) throw new IOException("A website file is missing.");
            byte[] value = assets.optString(name).getBytes(StandardCharsets.UTF_8);
            if (value.length > 100000 || (total += value.length) > TOTAL_LIMIT) throw new IOException("The website preview is too large.");
            files.put(name, value);
        }
    }
    static boolean uuid(String value) {
        try { return UUID.fromString(value).toString().equals(value); } catch (Exception error) { return false; }
    }
    static String save(Context context, JSONObject body) throws IOException {
        new SiteBundle(body);
        File folder = new File(context.getCacheDir(), "site-previews");
        if (!folder.isDirectory() && !folder.mkdirs()) throw new IOException("The preview could not be prepared.");
        File[] old = folder.listFiles();
        if (old != null) for (File file : old) if (file.isFile() && file.lastModified() < System.currentTimeMillis() - 3600000) file.delete();
        String key = UUID.randomUUID().toString();
        Files.write(new File(folder, key + ".json").toPath(), body.toString().getBytes(StandardCharsets.UTF_8));
        return key;
    }
    static SiteBundle load(Context context, String key) throws IOException {
        if (!uuid(key)) throw new IOException("The preview identifier is invalid.");
        File file = new File(new File(context.getCacheDir(), "site-previews"), key + ".json");
        if (file.length() == 0 || file.length() > 1900000) throw new IOException("The preview is no longer available. Open it again from Sites.");
        try { return new SiteBundle(new JSONObject(new String(Files.readAllBytes(file.toPath()), StandardCharsets.UTF_8))); }
        catch (IOException error) { throw error; }
        catch (Exception error) { throw new IOException("The saved preview could not be read."); }
    }
}
