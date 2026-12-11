package ai.naadan.mobile;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertThrows;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

import java.io.IOException;

/** Additional origin and credential boundary cases, independent of Keystore. */
public final class PairingValidationBoundaryTest {
    @Test
    public void malformedOriginsCannotReachAConnection() {
        for (String url :
                new String[] {
                    null,
                    "",
                    " https://192.168.1.1:8765",
                    "https://192.168.1.1:8765\n",
                    "https://192.168.1.1:8765/;parameter",
                    "https://192.168.1.1:8765/%2e%2e",
                    "https://192.168.1.1:8765\\attacker",
                    "https://192%2e168%2e1%2e1:8765",
                    "https://192.168.1.1:8765@attacker.invalid",
                    "https://192.168.1.1:65536",
                    "https://192.168.1.1:+8765",
                    "https://192.168.1.1:2147483648"
                }) {
            assertThrows(IOException.class, () -> PairingStore.validateUrl(url));
        }
    }

    @Test
    public void privateAddressRangeEdgesRemainExplicit() throws IOException {
        for (String host : new String[] {"172.16.0.0", "172.31.255.255", "10.0.0.1", "192.168.255.254"}) {
            assertEquals(
                    "https://" + host + ":65535", PairingStore.validateUrl("https://" + host + ":65535/"));
        }
        for (String host : new String[] {"172.15.255.255", "172.32.0.0", "192.167.255.255", "11.0.0.1"}) {
            assertThrows(IOException.class, () -> PairingStore.validateUrl("https://" + host + ":65535"));
        }
    }

    @Test
    public void nonAsciiOrWhitespaceCredentialsCannotBeStored() {
        for (String token :
                new String[] {
                    "é".repeat(43), "a".repeat(42) + " ", "a".repeat(42) + "\n", "a".repeat(42) + ":"
                }) {
            assertThrows(
                    IOException.class,
                    () -> new PairingStore.Pairing("https://127.0.0.1:8765", token, "a".repeat(64)));
        }
    }

    @Test
    public void credentialRefreshCannotReplaceTheCertificateIdentity() throws IOException {
        PairingStore.Pairing saved =
                new PairingStore.Pairing("https://192.168.1.1:8765", "a".repeat(43), "a".repeat(64));
        PairingStore.Pairing refresh =
                new PairingStore.Pairing("https://10.0.0.2:8765", "b".repeat(43), "A".repeat(64));
        PairingStore.Pairing replacement =
                new PairingStore.Pairing("https://192.168.1.1:8765", "a".repeat(43), "b".repeat(64));
        assertTrue(saved.sameIdentity(refresh));
        assertFalse(saved.sameIdentity(replacement));
        assertFalse(saved.sameIdentity(null));
    }
}
