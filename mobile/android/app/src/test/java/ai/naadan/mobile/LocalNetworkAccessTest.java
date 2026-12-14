package ai.naadan.mobile;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import java.util.concurrent.atomic.AtomicBoolean;

import org.junit.Test;

public final class LocalNetworkAccessTest {
    @Test public void previousAndroidVersionsNeverQueryAnUnknownPermission() {
        for (int sdk = 26; sdk <= 36; sdk++) {
            assertTrue(LocalNetworkAccess.permitted(sdk, () -> {
                throw new AssertionError("Unexpected permission query on a legacy device");
            }));
        }
    }

    @Test public void denialGrantAndRevocationAreRecheckedWithoutCaching() {
        AtomicBoolean permission = new AtomicBoolean(false);
        assertFalse(LocalNetworkAccess.permitted(37, permission::get));
        permission.set(true);
        assertTrue(LocalNetworkAccess.permitted(37, permission::get));
        permission.set(false);
        assertFalse(LocalNetworkAccess.permitted(37, permission::get));
        assertFalse(LocalNetworkAccess.permitted(38, permission::get));
    }
}
