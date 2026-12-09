package ai.naadan.mobile;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertThrows;
import static org.junit.Assert.assertTrue;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.URL;
import java.security.cert.Certificate;
import java.util.concurrent.atomic.AtomicInteger;
import javax.net.ssl.HttpsURLConnection;
import org.junit.Test;

/** Mock connection tests: these exercise request handling, not a live TLS handshake. */
public final class BridgeClientRecoveryTest {
    private static final class Response extends HttpsURLConnection {
        private final int status;
        private final String retryAfter;
        int bodyReads;
        boolean disconnected;

        Response(URL url, int status, String retryAfter) {
            super(url); this.status = status; this.retryAfter = retryAfter;
        }
        @Override public int getResponseCode() { return status; }
        @Override public String getHeaderField(String field) { return "Retry-After".equals(field) ? retryAfter : null; }
        @Override public InputStream getErrorStream() {
            bodyReads++;
            return new ByteArrayInputStream(new byte[0]);
        }
        @Override public void disconnect() { disconnected = true; }
        @Override public boolean usingProxy() { return false; }
        @Override public void connect() { }
        @Override public String getCipherSuite() { return "mock"; }
        @Override public Certificate[] getLocalCertificates() { return new Certificate[0]; }
        @Override public Certificate[] getServerCertificates() { return new Certificate[0]; }
    }

    private static PairingStore.Pairing pairing() throws IOException {
        return new PairingStore.Pairing("https://127.0.0.1:8765", "a".repeat(43), "ab".repeat(32));
    }

    @Test
    public void revokedCredentialUsesFixedMessageWithoutReadingErrorBody() throws Exception {
        Response response = new Response(new URL(pairing().url), 401, null);
        try (BridgeClient client = new BridgeClient(pairing(), null, 4000, 8000, url -> response)) {
            BridgeClient.ApiException error = assertThrows(BridgeClient.ApiException.class,
                    () -> client.request("GET", "/v1/status", null));
            assertEquals(401, error.status);
            assertEquals(BridgeRecovery.CREDENTIAL_CHANGED, error.getMessage());
            assertFalse(error.getMessage().contains(pairing().token));
            assertEquals(0, response.bodyReads);
            assertTrue(response.disconnected);
            assertFalse(response.getInstanceFollowRedirects());
        }
    }

    @Test
    public void rateLimitDefersAnotherConnectionAndKeepsTheExistingPairing() throws Exception {
        Response response = new Response(new URL(pairing().url), 429, "9999");
        AtomicInteger opens = new AtomicInteger();
        try (BridgeClient client = new BridgeClient(pairing(), null, 4000, 8000, url -> {
            opens.incrementAndGet(); return response;
        })) {
            BridgeClient.ApiException first = assertThrows(BridgeClient.ApiException.class,
                    () -> client.request("GET", "/v1/status", null));
            BridgeClient.ApiException second = assertThrows(BridgeClient.ApiException.class,
                    () -> client.request("GET", "/v1/conversations", null));
            assertEquals(429, first.status);
            assertEquals(300, first.retryAfterSeconds);
            assertEquals(429, second.status);
            assertTrue(second.retryAfterSeconds > 0 && second.retryAfterSeconds <= 300);
            assertEquals(1, opens.get());
            assertEquals(0, response.bodyReads);
            assertTrue(response.disconnected);
        }
    }

    @Test
    public void malformedRetryAfterStillDefersRequestsAndClosedClientNeverOpensOne() throws Exception {
        Response response = new Response(new URL(pairing().url), 429, "-1\r\nanything");
        AtomicInteger opens = new AtomicInteger();
        BridgeClient client = new BridgeClient(pairing(), null, 4000, 8000, url -> {
            opens.incrementAndGet(); return response;
        });
        try {
            BridgeClient.ApiException error = assertThrows(BridgeClient.ApiException.class,
                    () -> client.request("GET", "/v1/status", null));
            assertEquals(30, error.retryAfterSeconds);
            assertThrows(IOException.class, () -> client.request("GET", "/v1/status?token=fixture", null));
        } finally { client.close(); }
        assertThrows(IOException.class, () -> client.request("GET", "/v1/status", null));
        assertEquals(1, opens.get());
    }
}
