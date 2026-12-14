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
        if (!uuid(siteId) || !uuid(versionId)) throw UiErrors.error(R.string.phone_error_the_website_version_identifier_is_invalid, "The website version identifier is invalid.");
        JSONObject assets = body.optJSONObject("files");
        if (assets == null || assets.length() != 3) throw UiErrors.error(R.string.phone_error_the_website_must_contain_three_local_files, "The website must contain three local files.");
        int total = 0;
        for (String name : new String[]{"index.html", "style.css", "app.js"}) {
            if (!(assets.opt(name) instanceof String)) throw UiErrors.error(R.string.phone_error_a_website_file_is_missing, "A website file is missing.");
            byte[] value = assets.optString(name).getBytes(StandardCharsets.UTF_8);
            if (value.length > 100000 || (total += value.length) > TOTAL_LIMIT) throw UiErrors.error(R.string.phone_error_the_website_preview_is_too_large, "The website preview is too large.");
            files.put(name, value);
        }
    }
    static boolean uuid(String value) {
        try { return UUID.fromString(value).toString().equals(value); } catch (Exception error) { return false; }
    }
    static String save(Context context, JSONObject body) throws IOException {
        new SiteBundle(body);
        File folder = new File(context.getCacheDir(), "site-previews");
        if (!folder.isDirectory() && !folder.mkdirs()) throw UiErrors.error(R.string.phone_error_the_preview_could_not_be_prepared, "The preview could not be prepared.");
        File[] old = folder.listFiles();
        if (old != null) for (File file : old) if (file.isFile() && file.lastModified() < System.currentTimeMillis() - 3600000) file.delete();
        String key = UUID.randomUUID().toString();
        Files.write(new File(folder, key + ".json").toPath(), body.toString().getBytes(StandardCharsets.UTF_8));
        return key;
    }
    static SiteBundle load(Context context, String key) throws IOException {
        if (!uuid(key)) throw UiErrors.error(R.string.phone_error_the_preview_identifier_is_invalid, "The preview identifier is invalid.");
        File file = new File(new File(context.getCacheDir(), "site-previews"), key + ".json");
        if (file.length() == 0 || file.length() > 1900000) throw UiErrors.error(R.string.phone_error_the_preview_is_no_longer_available_open_it_again, "The preview is no longer available. Open it again from Sites.");
        try { return new SiteBundle(new JSONObject(new String(Files.readAllBytes(file.toPath()), StandardCharsets.UTF_8))); }
        catch (IOException error) { throw error; }
        catch (Exception error) { throw UiErrors.error(R.string.phone_error_the_saved_preview_could_not_be_read, "The saved preview could not be read."); }
    }
}
