package ai.naadan.mobile;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertThrows;

import java.io.IOException;
import org.junit.Test;

/** Exercises the existing URL/identity validation without Keystore or a network. */
public final class PairingStoreTest {
    @Test
    public void canonicalPrivateAndLoopbackUrlsAreAccepted() throws IOException {
        for (String host : new String[]{"192.168.1.20", "10.0.0.2", "172.16.0.2", "169.254.1.2", "127.0.0.1"}) {
            String url = "https://" + host + ":8765";
            assertEquals(url, PairingStore.validateUrl(url + "/"));
        }
    }

    @Test
    public void publicAndNamedHostsAreRejected() {
        for (String host : new String[]{"8.8.8.8", "172.32.0.1", "192.169.1.2", "example.com", "localhost", "[::1]"}) {
            assertThrows(IOException.class, () -> PairingStore.validateUrl("https://" + host + ":8765"));
        }
    }

    @Test
    public void urlCannotCarryUserInfoQueriesPathsOrFragments() {
        for (String url : new String[]{
                "http://192.168.1.20:8765", "https://user@192.168.1.20:8765",
                "https://192.168.1.20:8765/private", "https://192.168.1.20:8765?token=fixture",
                "https://192.168.1.20:8765#fragment", "https://192.168.1.20", "https://192.168.1.20:0"}) {
            assertThrows(IOException.class, () -> PairingStore.validateUrl(url));
        }
    }

    @Test
    public void ambiguousOrMalformedIpv4IsRejected() {
        for (String host : new String[]{"192.168.001.20", "192.168.1.256", "127.1", "2130706433"}) {
            assertThrows(IOException.class, () -> PairingStore.validateUrl("https://" + host + ":8765"));
        }
    }

    @Test
    public void tokenAndFingerprintShapesAreRequired() {
        String url = "https://192.168.1.20:8765";
        assertThrows(IOException.class, () -> new PairingStore.Pairing(url, null, "a".repeat(64)));
        assertThrows(IOException.class, () -> new PairingStore.Pairing(url, "a".repeat(42), "a".repeat(64)));
        assertThrows(IOException.class, () -> new PairingStore.Pairing(url, "a".repeat(43), null));
        assertThrows(IOException.class, () -> new PairingStore.Pairing(url, "a".repeat(43), "z".repeat(64)));
    }

    @Test
    public void fingerprintIsNormalizedWithoutChangingToken() throws IOException {
        String token = "a".repeat(43);
        PairingStore.Pairing pairing = new PairingStore.Pairing("https://127.0.0.1:8765", token, "AB".repeat(32));
        assertEquals("ab".repeat(32), pairing.fingerprint);
        assertEquals(token, pairing.token);
    }
}
