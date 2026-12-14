package ai.naadan.mobile;

import android.content.Context;
import android.net.ConnectivityManager;
import android.net.LinkAddress;
import android.net.LinkProperties;
import android.net.Network;
import android.net.NetworkCapabilities;
import org.json.JSONObject;
import java.io.IOException;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.net.URI;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.Set;
import java.util.concurrent.CompletionService;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorCompletionService;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.function.BooleanSupplier;

/** Bounded Wi-Fi-only rediscovery: an exact saved TLS pin is required before credentials leave the phone. */
public final class LaptopDiscovery {
    public static final class Found {
        public final PairingStore.Pairing pairing;
        public final JSONObject status;
        final Network network;
        Found(PairingStore.Pairing pairing, JSONObject status, Network network) { this.pairing = pairing; this.status = status; this.network = network; }
    }

    static long number(byte[] bytes) {
        return ((long)(bytes[0] & 255) << 24) | ((long)(bytes[1] & 255) << 16) | ((long)(bytes[2] & 255) << 8) | (bytes[3] & 255);
    }

    static String address(long value) { return ((value >> 24) & 255) + "." + ((value >> 16) & 255) + "." + ((value >> 8) & 255) + "." + (value & 255); }

    static ArrayList<String> candidates(long own, int prefix, String previous, int maximum) {
        LinkedHashSet<String> result = new LinkedHashSet<>();
        if (prefix < 1 || prefix > 32) return new ArrayList<>();
        long mask = (0xffffffffL << (32 - prefix)) & 0xffffffffL, start = own & mask, end = start | (~mask & 0xffffffffL);
        long first = prefix <= 30 ? start + 1 : start, last = prefix <= 30 ? end - 1 : end;
        try {
            InetAddress old = InetAddress.getByName(previous);
            if (old instanceof Inet4Address) { long value = number(old.getAddress()); if (value >= first && value <= last && value != own) result.add(previous); }
        } catch (Exception ignored) { }
        // A phone-sized automatic search checks the current /24 first. Explicit
        // Find laptop can check more of a larger Wi-Fi subnet within its budget.
        long nearby = own & 0xffffff00L;
        for (long value = Math.max(first, nearby + 1); value <= Math.min(last, nearby + 254) && result.size() < maximum; value++) if (value != own) result.add(address(value));
        for (long value = first; value <= last && result.size() < maximum; value++) if (value != own) result.add(address(value));
        return new ArrayList<>(result);
    }

    public static Found find(Context context, PairingStore.Pairing paired, boolean extended) throws IOException {
        return find(context, paired, extended, () -> true);
    }

    public static Found find(Context context, PairingStore.Pairing paired, boolean extended, BooleanSupplier allowed) throws IOException {
        if (!LocalNetworkAccess.allowed(context)) return null;
        try {
            URI old = new URI(paired.url);
            if (old.getHost().startsWith("127.")) throw new IOException(context.getString(R.string.ui_discovery_usb_testing_addresses_need_a_new_wi_fi_connection_code_from_your));
            ConnectivityManager manager = (ConnectivityManager) context.getSystemService(Context.CONNECTIVITY_SERVICE);
            Network wifi = null; LinkAddress local = null;
            for (Network candidate : manager.getAllNetworks()) {
                NetworkCapabilities capabilities = manager.getNetworkCapabilities(candidate);
                LinkProperties properties = manager.getLinkProperties(candidate);
                if (capabilities == null || properties == null || !capabilities.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)) continue;
                for (LinkAddress value : properties.getLinkAddresses()) if (value.getAddress() instanceof Inet4Address && value.getAddress().isSiteLocalAddress()) { wifi = candidate; local = value; break; }
                if (wifi != null) break;
            }
            if (wifi == null || local == null) throw new IOException(context.getString(R.string.ui_discovery_connect_this_phone_to_wi_fi_before_finding_your_laptop));
            final Network activeWifi = wifi;
            ArrayList<String> hosts = candidates(number(local.getAddress().getAddress()), local.getPrefixLength(), old.getHost(), extended ? 1024 : 256);
            ExecutorService workers = Executors.newFixedThreadPool(16);
            CompletionService<Found> completed = new ExecutorCompletionService<>(workers);
            Set<BridgeClient> active = ConcurrentHashMap.newKeySet();
            ArrayList<Future<Found>> futures = new ArrayList<>();
            long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(extended ? 8 : 5);
            try {
                for (String host : hosts) futures.add(completed.submit(() -> {
                    if (!allowed.getAsBoolean() || System.nanoTime() >= deadline || Thread.currentThread().isInterrupted()) return null;
                    try (Socket probe = activeWifi.getSocketFactory().createSocket()) {
                        probe.connect(new InetSocketAddress(host, old.getPort()), 180);
                    } catch (IOException unavailable) { return null; }
                    PairingStore.Pairing candidate;
                    try { candidate = new PairingStore.Pairing("https://" + host + ":" + old.getPort(), paired.token, paired.fingerprint); }
                    catch (IOException invalid) { return null; }
                    if (!allowed.getAsBoolean() || !LocalNetworkAccess.allowed(context)) return null;
                    try (BridgeClient client = new BridgeClient(candidate, activeWifi, 500, 700)) {
                        active.add(client);
                        try {
                            JSONObject status = client.request("GET", "/v1/status", null);
                            return "naadan.ai".equals(status.optString("name")) && status.optBoolean("connected") ? new Found(candidate, status, activeWifi) : null;
                        } finally { active.remove(client); }
                    } catch (IOException untrustedOrUnavailable) { return null; }
                }));
                for (int count = 0; count < futures.size();) {
                    if (!allowed.getAsBoolean()) return null;
                    long remaining = deadline - System.nanoTime(); if (remaining <= 0) break;
                    Future<Found> ready = completed.poll(Math.min(remaining, TimeUnit.MILLISECONDS.toNanos(200)), TimeUnit.NANOSECONDS); if (ready == null) continue;
                    count++;
                    Found found = ready.get(); if (found != null) return found;
                }
                return null;
            } finally {
                for (Future<Found> future : futures) future.cancel(true);
                for (BridgeClient client : active) client.close();
                workers.shutdownNow();
            }
        } catch (IOException error) { throw error; }
        catch (Exception error) { throw new IOException(context.getString(R.string.ui_discovery_the_wi_fi_search_could_not_finish_try_find_laptop_again_or_copy_a)); }
    }

    private LaptopDiscovery() { }
}
