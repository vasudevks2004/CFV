package ai.naadan.mobile;

import android.annotation.SuppressLint;
import org.json.JSONObject;
import android.net.Network;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.URI;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.TimeUnit;
import java.util.regex.Pattern;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLSocketFactory;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;

/** A private-network-only client; it accepts exactly the laptop certificate paired by the user. */
public final class BridgeClient implements AutoCloseable {
    public static final class ApiException extends IOException {
        public final int status;
        public final int retryAfterSeconds;
        ApiException(int status, String message) { this(status, message, 0); }
        ApiException(int status, String message, int retryAfterSeconds) {
            super(message); this.status = status; this.retryAfterSeconds = retryAfterSeconds;
        }
    }
    public static final class IdentityException extends IOException {
        IdentityException() { super("The laptop certificate changed or expired. On your laptop, open Connect phone, renew its certificate if needed, then copy a fresh connection code. Verify it came from your own laptop."); }
    }
    private final PairingStore.Pairing pairing;
    private final SSLSocketFactory sockets;
    private final String host;
    private final ConnectionOpener opener;
    private final int connectTimeout, readTimeout;
    private final Set<HttpsURLConnection> active = ConcurrentHashMap.newKeySet();
    private volatile boolean closed;
    private volatile long retryAfterNanos;
    private static final String SITE_UUID = "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}";
    private static final Pattern CHAT_PATH = Pattern.compile("/v1/(status|preferences|conversations(/[1-9][0-9]{0,17}(/preferences)?)?|chat|jobs/" + SITE_UUID + "(/stop)?)");
    private static final Pattern SITE_PATH = Pattern.compile("/v1/sites(/" + SITE_UUID + "(/revisions|/restore|/(bundle|export)|/versions/" + SITE_UUID + "/(bundle|export))?)?");
    private static final Pattern SITE_JOB_PATH = Pattern.compile("/v1/site-jobs/" + SITE_UUID + "(/cancel)?");
    interface ConnectionOpener { HttpsURLConnection open(URL url) throws IOException; }
    static boolean supportedPath(String path) {
        return path != null && path.length() <= 256 && (CHAT_PATH.matcher(path).matches()
                || SITE_PATH.matcher(path).matches() || SITE_JOB_PATH.matcher(path).matches());
    }

    public BridgeClient(PairingStore.Pairing pairing) throws IOException {
        this(pairing, null, 4000, 8000);
    }

    // The paired self-signed leaf is the trust anchor: validate its expiry and
    // compare its exact SHA-256 pin before sending the pairing credential.
    BridgeClient(PairingStore.Pairing pairing, Network network, int connectTimeout, int readTimeout) throws IOException {
        this(pairing, network, connectTimeout, readTimeout, url -> (HttpsURLConnection)
                (network == null ? url.openConnection(java.net.Proxy.NO_PROXY) : network.openConnection(url, java.net.Proxy.NO_PROXY)));
    }

    @SuppressLint("CustomX509TrustManager")
    BridgeClient(PairingStore.Pairing pairing, Network network, int connectTimeout, int readTimeout,
            ConnectionOpener opener) throws IOException {
        this.pairing = pairing;
        this.connectTimeout = connectTimeout; this.readTimeout = readTimeout;
        this.opener = java.util.Objects.requireNonNull(opener);
        try {
            host = new URI(pairing.url).getHost();
            final byte[] expected = hex(pairing.fingerprint);
            X509TrustManager pinned = new X509TrustManager() {
                public X509Certificate[] getAcceptedIssuers() { return new X509Certificate[0]; }
                public void checkClientTrusted(X509Certificate[] chain, String type) throws CertificateException {
                    throw new CertificateException("Client certificates are not used.");
                }
                public void checkServerTrusted(X509Certificate[] chain, String type) throws CertificateException {
                    try {
                        if (chain == null || chain.length == 0) throw new CertificateException("Missing laptop certificate.");
                        chain[0].checkValidity();
                        byte[] actual = MessageDigest.getInstance("SHA-256").digest(chain[0].getEncoded());
                        if (!MessageDigest.isEqual(actual, expected)) throw new CertificateException("Laptop identity changed.");
                    } catch (CertificateException error) {
                        throw error;
                    } catch (Exception error) {
                        throw new CertificateException("The laptop identity could not be verified.");
                    }
                }
            };
            SSLContext tls = SSLContext.getInstance("TLS");
            tls.init(null, new TrustManager[]{pinned}, new SecureRandom());
            sockets = tls.getSocketFactory();
        } catch (Exception error) {
            throw new IOException("This laptop connection could not be initialized.");
        }
    }

    private static byte[] hex(String value) {
        byte[] result = new byte[value.length() / 2];
        for (int i = 0; i < result.length; i++) result[i] = (byte) Integer.parseInt(value.substring(i * 2, i * 2 + 2), 16);
        return result;
    }

    public JSONObject request(String method, String path, JSONObject body) throws IOException {
        if (closed) throw new IOException("The laptop connection is closed.");
        if (!supportedPath(path)) {
            throw new IOException("Unsupported phone request.");
        }
        int remaining = BridgeRecovery.remainingSeconds(retryAfterNanos, System.nanoTime());
        if (remaining > 0) throw throttled(remaining);
        HttpsURLConnection connection = null;
        try {
            URL url = new URL(pairing.url + path);
            connection = opener.open(url);
            active.add(connection);
            if (closed) throw new IOException("The laptop connection is closed.");
            connection.setSSLSocketFactory(sockets);
            connection.setHostnameVerifier((name, session) -> host.equals(name));
            connection.setInstanceFollowRedirects(false);
            connection.setConnectTimeout(connectTimeout);
            connection.setReadTimeout(readTimeout);
            connection.setUseCaches(false);
            connection.setRequestMethod(method);
            connection.setRequestProperty("Accept", "application/json");
            connection.setRequestProperty("User-Agent", "naadan.ai Android/1.4");
            // HttpsURLConnection performs the pinned TLS handshake before transmitting headers.
            connection.setRequestProperty("Authorization", "Bearer " + pairing.token);
            if (body != null) {
                byte[] bytes = body.toString().getBytes(StandardCharsets.UTF_8);
                if (bytes.length > 32768) throw new IOException("This message is too large. Shorten it and try again.");
                connection.setDoOutput(true);
                connection.setRequestProperty("Content-Type", "application/json");
                connection.setFixedLengthStreamingMode(bytes.length);
                try (OutputStream output = connection.getOutputStream()) { output.write(bytes); }
            }
            int status = connection.getResponseCode();
            if (status >= 300 && status < 400) throw new IOException("The laptop redirected this request. Reconnect using a new connection code.");
            // Auth/lockout messages are fixed and require no response-body parsing.
            if (status == 401) throw new ApiException(status, BridgeRecovery.CREDENTIAL_CHANGED);
            if (status == 429) {
                int delay = BridgeRecovery.retryAfterSeconds(connection.getHeaderField("Retry-After"));
                deferRequests(delay);
                throw throttled(delay);
            }
            InputStream input = status >= 400 ? connection.getErrorStream() : connection.getInputStream();
            byte[] bytes = readBounded(input);
            JSONObject result;
            try { result = new JSONObject(new String(bytes, StandardCharsets.UTF_8)); }
            catch (Exception error) { throw new IOException("The laptop returned an unreadable response."); }
            if (status < 200 || status >= 300) {
                String message = result.optString("error", "The laptop could not complete this request.")
                        .replace(pairing.token, "[removed]");
                throw new ApiException(status, message.substring(0, Math.min(500, message.length())));
            }
            return result;
        } catch (ApiException error) {
            throw error;
        } catch (javax.net.ssl.SSLException error) {
            throw new IdentityException();
        } catch (java.net.SocketTimeoutException error) {
            throw new IOException("The laptop took too long to respond. Keep it awake and check the Wi-Fi connection.");
        } catch (java.net.ConnectException | java.net.NoRouteToHostException | java.net.UnknownHostException error) {
            throw new IOException("Cannot reach your laptop. Keep naadan.ai open and both devices on the same Wi-Fi.");
        } finally {
            if (connection != null) { active.remove(connection); connection.disconnect(); }
        }
    }

    private static ApiException throttled(int seconds) {
        return new ApiException(429, "Phone access is temporarily limited. Wait " + seconds
                + " seconds, then try again. Your saved connection and messages are kept.", seconds);
    }

    private synchronized void deferRequests(int seconds) {
        long now = System.nanoTime();
        long deadline = now + TimeUnit.SECONDS.toNanos(seconds);
        if (retryAfterNanos == 0 || deadline - retryAfterNanos > 0) {
            retryAfterNanos = deadline;
        }
    }

    private static byte[] readBounded(InputStream input) throws IOException {
        if (input == null) return new byte[0];
        try (InputStream stream = input; ByteArrayOutputStream output = new ByteArrayOutputStream()) {
            byte[] buffer = new byte[8192];
            int size;
            while ((size = stream.read(buffer)) != -1) {
                if (output.size() + size > 2097152) throw new IOException("The laptop response is too large to display.");
                output.write(buffer, 0, size);
            }
            return output.toByteArray();
        }
    }

    @Override public void close() {
        closed = true;
        for (HttpsURLConnection connection : active) connection.disconnect();
        active.clear();
    }
}
