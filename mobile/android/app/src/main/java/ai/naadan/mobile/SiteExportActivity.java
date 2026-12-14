package ai.naadan.mobile;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.util.Base64;
import android.widget.Toast;
import org.json.JSONObject;
import java.io.File;
import java.io.IOException;
import java.io.OutputStream;
import java.nio.file.Files;
import java.security.MessageDigest;
import java.util.UUID;

/** Exports a bounded verified ZIP only to the destination selected in Android's picker. */
public final class SiteExportActivity extends Activity {
    private String key;
    static String prepare(Context context, JSONObject export) throws IOException {
        try {
            if (!"application/zip".equals(export.optString("media_type")) || export.optString("data_base64").length() > 466668)
                throw new IOException(context.getString(R.string.ui_export_the_laptop_returned_an_invalid_website_export));
            byte[] bytes = Base64.decode(export.getString("data_base64"), Base64.DEFAULT);
            if (bytes.length > 350000 || bytes.length < 4 || bytes.length != export.optInt("bytes")
                    || bytes[0] != 'P' || bytes[1] != 'K') throw new IOException(context.getString(R.string.ui_export_the_website_zip_is_incomplete));
            byte[] expected = MessageDigest.getInstance("SHA-256").digest(bytes);
            StringBuilder digest = new StringBuilder(); for (byte value : expected) digest.append(String.format(java.util.Locale.ROOT, "%02x", value & 255));
            if (!digest.toString().equals(export.optString("sha256"))) throw new IOException(context.getString(R.string.ui_export_the_website_zip_failed_its_integrity_check));
            String key = UUID.randomUUID().toString(); Files.write(new File(context.getCacheDir(), "site-export-" + key + ".zip").toPath(), bytes);
            return key;
        } catch (IOException error) { throw error; }
        catch (Exception error) { throw new IOException(context.getString(R.string.ui_export_the_website_export_could_not_be_prepared)); }
    }
    @Override public void onCreate(Bundle state) {
        super.onCreate(state); key = getIntent().getStringExtra("export_key");
        File file = file();
        if (file == null || !file.isFile() || file.length() > 350000) { finish(); return; }
        if (state == null) {
            String name = getIntent().getStringExtra("filename");
            if (name == null) name = "naadan-website.zip";
            name = name.replaceAll("[^A-Za-z0-9._-]", "-"); if (name.length() > 100) name = name.substring(0, 100);
            if (!name.endsWith(".zip")) name += ".zip";
            Intent save = new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                    .setType("application/zip").putExtra(Intent.EXTRA_TITLE, name);
            startActivityForResult(save, 71);
        }
    }
    private File file() { return SiteBundle.uuid(key) ? new File(getCacheDir(), "site-export-" + key + ".zip") : null; }
    @Override protected void onActivityResult(int request, int result, Intent intent) {
        super.onActivityResult(request, result, intent);
        if (request == 71 && result == RESULT_OK && intent != null && intent.getData() != null) {
            try {
                Uri destination = intent.getData(); File source = file();
                if (source == null || source.length() > 350000) throw new IOException(getString(R.string.ui_export_the_export_is_unavailable));
                try (OutputStream output = getContentResolver().openOutputStream(destination, "w")) {
                    if (output == null) throw new IOException(getString(R.string.ui_export_the_selected_file_could_not_be_opened));
                    output.write(Files.readAllBytes(source.toPath()));
                }
                Toast.makeText(this, getString(R.string.ui_export_website_zip_saved), Toast.LENGTH_LONG).show();
            } catch (Exception error) { Toast.makeText(this, getString(R.string.ui_export_the_zip_could_not_be_saved_return_to_sites_and_try_again), Toast.LENGTH_LONG).show(); }
        }
        finish();
    }
    @Override protected void onDestroy() { if (isFinishing() && file() != null) file().delete(); super.onDestroy(); }
}
