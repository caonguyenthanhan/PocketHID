package dev.aleian.pockethid.bridge

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class DesktopQrPairingTest {

    @Test
    fun `parse accepts full valid URI with BT MAC LAN config and URL-encoded Vietnamese name`() {
        val uri = "pockethid://pair?v=1&name=M%C3%A1y%20t%C3%ADnh%20An&bt=aa:bb:cc:dd:ee:ff&ip=192.168.1.50&port=8765&token=SecretToken_1234"
        val result = DesktopQrPairing.parse(uri)
        assertTrue("Expected Valid but got $result", result is QrPairingParseResult.Valid)

        val payload = (result as QrPairingParseResult.Valid).payload
        assertEquals(1, payload.version)
        assertEquals("Máy tính An", payload.pcName)
        assertEquals("AA:BB:CC:DD:EE:FF", payload.bluetoothMac)
        assertEquals("192.168.1.50", payload.lanHost)
        assertEquals(8765, payload.lanPort)
        assertEquals("SecretToken_1234", payload.lanToken)
    }

    @Test
    fun `parse decodes plus-encoded spaces and trailing slash in URI`() {
        val uri = "pockethid://pair/?v=1&name=My+Gaming+PC&bt=01:23:45:67:89:AB&ip=my-pc.local&port=9001&token=AbCdEfGh12345678"
        val result = DesktopQrPairing.parse(uri)
        assertTrue("Expected Valid but got $result", result is QrPairingParseResult.Valid)

        val payload = (result as QrPairingParseResult.Valid).payload
        assertEquals("My Gaming PC", payload.pcName)
        assertEquals("01:23:45:67:89:AB", payload.bluetoothMac)
        assertEquals("my-pc.local", payload.lanHost)
        assertEquals(9001, payload.lanPort)
        assertEquals("AbCdEfGh12345678", payload.lanToken)
    }

    @Test
    fun `parse accepts BT-only URI with default PC name fallback`() {
        val uri = "pockethid://pair?v=1&bt=11:22:33:44:55:66"
        val result = DesktopQrPairing.parse(uri)
        assertTrue("Expected Valid but got $result", result is QrPairingParseResult.Valid)

        val payload = (result as QrPairingParseResult.Valid).payload
        assertEquals(DesktopQrPairing.DEFAULT_PC_NAME, payload.pcName)
        assertEquals("11:22:33:44:55:66", payload.bluetoothMac)
        assertNull(payload.lanHost)
        assertEquals(DesktopLanBridgeClient.DEFAULT_PORT, payload.lanPort)
        assertNull(payload.lanToken)
    }

    @Test
    fun `parse accepts LAN-only URI with omitted port defaulting to 8765`() {
        val uri = "pockethid://pair?v=1&name=Workstation&ip=10.0.0.25&token=Token12345678"
        val result = DesktopQrPairing.parse(uri)
        assertTrue("Expected Valid but got $result", result is QrPairingParseResult.Valid)

        val payload = (result as QrPairingParseResult.Valid).payload
        assertEquals("Workstation", payload.pcName)
        assertNull(payload.bluetoothMac)
        assertEquals("10.0.0.25", payload.lanHost)
        assertEquals(8765, payload.lanPort)
        assertEquals("Token12345678", payload.lanToken)
    }

    @Test
    fun `parse accepts empty optional query params when remaining channel is valid`() {
        val uri = "pockethid://pair?v=1&name=Studio&bt=AA:BB:CC:DD:EE:FF&ip=&port=&token="
        val result = DesktopQrPairing.parse(uri)
        assertTrue("Expected Valid but got $result", result is QrPairingParseResult.Valid)

        val payload = (result as QrPairingParseResult.Valid).payload
        assertEquals("Studio", payload.pcName)
        assertEquals("AA:BB:CC:DD:EE:FF", payload.bluetoothMac)
        assertNull(payload.lanHost)
        assertEquals(8765, payload.lanPort)
        assertNull(payload.lanToken)
    }

    @Test
    fun `parse accepts compact JSON fallback for full BT-only and LAN-only payloads`() {
        val fullJson = """{"v":1,"name":"PC Văn Phòng","bt":"de:ad:be:ef:00:01","ip":"172.16.4.10","port":8888,"token":"ValidToken_9999"}"""
        val fullRes = DesktopQrPairing.parse(fullJson)
        assertTrue("Expected Valid full JSON but got $fullRes", fullRes is QrPairingParseResult.Valid)
        val full = (fullRes as QrPairingParseResult.Valid).payload
        assertEquals(1, full.version)
        assertEquals("PC Văn Phòng", full.pcName)
        assertEquals("DE:AD:BE:EF:00:01", full.bluetoothMac)
        assertEquals("172.16.4.10", full.lanHost)
        assertEquals(8888, full.lanPort)
        assertEquals("ValidToken_9999", full.lanToken)

        val btJson = """{"v":1,"bt":"AA:BB:CC:DD:EE:FF"}"""
        val btRes = DesktopQrPairing.parse(btJson)
        assertTrue("Expected Valid BT-only JSON but got $btRes", btRes is QrPairingParseResult.Valid)
        val bt = (btRes as QrPairingParseResult.Valid).payload
        assertEquals(DesktopQrPairing.DEFAULT_PC_NAME, bt.pcName)
        assertEquals("AA:BB:CC:DD:EE:FF", bt.bluetoothMac)
        assertNull(bt.lanHost)

        val lanJson = """{"v":"1","name":"MacBook","ip":"localhost","port":"1024","token":"12345678"}"""
        val lanRes = DesktopQrPairing.parse(lanJson)
        assertTrue("Expected Valid LAN-only JSON but got $lanRes", lanRes is QrPairingParseResult.Valid)
        val lan = (lanRes as QrPairingParseResult.Valid).payload
        assertEquals("MacBook", lan.pcName)
        assertNull(lan.bluetoothMac)
        assertEquals("localhost", lan.lanHost)
        assertEquals(1024, lan.lanPort)
        assertEquals("12345678", lan.lanToken)
    }

    @Test
    fun `parse rejects wrong scheme wrong host extra path and malformed URI`() {
        val invalidUris = listOf(
            "",
            "   ",
            "hello world",
            "https://pair?v=1&bt=AA:BB:CC:DD:EE:FF",
            "http://pockethid/pair?v=1&bt=AA:BB:CC:DD:EE:FF",
            "bluetooth://pair?v=1&bt=AA:BB:CC:DD:EE:FF",
            "pockethid://other?v=1&bt=AA:BB:CC:DD:EE:FF",
            "pockethid://pair/evil?v=1&bt=AA:BB:CC:DD:EE:FF",
            "pockethid://user@pair?v=1&bt=AA:BB:CC:DD:EE:FF",
            "pockethid://pair:8765?v=1&bt=AA:BB:CC:DD:EE:FF",
            "pockethid://pair",
            "pockethid://pair?",
            "pockethid://pair?v=1&name=%ZZ&bt=AA:BB:CC:DD:EE:FF"
        )
        for (raw in invalidUris) {
            val res = DesktopQrPairing.parse(raw)
            assertTrue("Expected Invalid for '$raw' but got $res", res is QrPairingParseResult.Invalid)
        }
    }

    @Test
    fun `parse rejects missing or unsupported protocol version`() {
        val invalidVersions = listOf(
            "pockethid://pair?bt=AA:BB:CC:DD:EE:FF",
            "pockethid://pair?v=0&bt=AA:BB:CC:DD:EE:FF",
            "pockethid://pair?v=2&bt=AA:BB:CC:DD:EE:FF",
            "pockethid://pair?v=abc&bt=AA:BB:CC:DD:EE:FF",
            """{"bt":"AA:BB:CC:DD:EE:FF"}""",
            """{"v":2,"bt":"AA:BB:CC:DD:EE:FF"}""",
            """{"v":1.5,"bt":"AA:BB:CC:DD:EE:FF"}""",
            """{"v":true,"bt":"AA:BB:CC:DD:EE:FF"}"""
        )
        for (raw in invalidVersions) {
            val res = DesktopQrPairing.parse(raw)
            assertTrue("Expected Invalid version for '$raw' but got $res", res is QrPairingParseResult.Invalid)
        }
    }

    @Test
    fun `parse enforces SSRF local-host guard and strictly rejects public IPs and internet domains`() {
        val forbiddenHosts = listOf(
            "8.8.8.8",
            "1.1.1.1",
            "0.0.0.0",
            "172.15.255.255",
            "172.32.0.1",
            "192.169.1.1",
            "example.com",
            "attacker.evil.com",
            "sub.host.local",
            "http://192.168.1.5"
        )
        for (host in forbiddenHosts) {
            val lanOnlyUri = "pockethid://pair?v=1&ip=$host&port=8765&token=SecretToken123"
            assertTrue(
                "Expected SSRF rejection for URI host '$host'",
                DesktopQrPairing.parse(lanOnlyUri) is QrPairingParseResult.Invalid
            )

            // Even if a valid BT MAC is also present, a public IP MUST still fail closed!
            val mixedUri = "pockethid://pair?v=1&bt=AA:BB:CC:DD:EE:FF&ip=$host&port=8765&token=SecretToken123"
            assertTrue(
                "Expected SSRF rejection for mixed BT+public host '$host'",
                DesktopQrPairing.parse(mixedUri) is QrPairingParseResult.Invalid
            )

            val json = """{"v":1,"ip":"$host","port":8765,"token":"SecretToken123"}"""
            assertTrue(
                "Expected SSRF rejection for JSON host '$host'",
                DesktopQrPairing.parse(json) is QrPairingParseResult.Invalid
            )
        }
    }

    @Test
    fun `parse rejects malformed Bluetooth MAC addresses`() {
        val badMacs = listOf(
            "AA-BB-CC-DD-EE-FF",
            "AABBCCDDEEFF",
            "AA:BB:CC:DD:EE",
            "AA:BB:CC:DD:EE:FF:00",
            "GG:BB:CC:DD:EE:FF",
            "AA:BB:CC:DD:EE:F"
        )
        for (mac in badMacs) {
            val uri = "pockethid://pair?v=1&bt=$mac"
            assertTrue(
                "Expected Invalid MAC for '$mac'",
                DesktopQrPairing.parse(uri) is QrPairingParseResult.Invalid
            )
        }
    }

    @Test
    fun `parse rejects out-of-range or non-numeric LAN ports`() {
        val badPorts = listOf("0", "80", "443", "1023", "65536", "99999", "-8765", "abc", "   ")
        for (port in badPorts) {
            val uri = "pockethid://pair?v=1&ip=192.168.1.10&port=$port&token=SecretToken123"
            assertTrue(
                "Expected Invalid port for '$port'",
                DesktopQrPairing.parse(uri) is QrPairingParseResult.Invalid
            )
        }
        assertTrue(
            DesktopQrPairing.parse("""{"v":1,"ip":"192.168.1.10","port":80,"token":"SecretToken123"}""")
                is QrPairingParseResult.Invalid
        )
        assertTrue(
            DesktopQrPairing.parse("""{"v":1,"ip":"192.168.1.10","port":70000,"token":"SecretToken123"}""")
                is QrPairingParseResult.Invalid
        )
    }

    @Test
    fun `parse rejects short overlong whitespace or control-char LAN tokens`() {
        val badTokens = listOf(
            "short",
            "1234567",
            "a".repeat(257),
            "token%20with%20space",
            "token+with+plus",
            "token%0Anewline",
            "token%0Dreturn",
            "%20%20%20%20%20%20%20%20"
        )
        for (token in badTokens) {
            val uri = "pockethid://pair?v=1&ip=192.168.1.10&port=8765&token=$token"
            assertTrue(
                "Expected Invalid token for '$token'",
                DesktopQrPairing.parse(uri) is QrPairingParseResult.Invalid
            )
        }
        assertTrue(
            DesktopQrPairing.parse("""{"v":1,"ip":"192.168.1.10","port":8765,"token":"bad token 123"}""")
                is QrPairingParseResult.Invalid
        )
    }

    @Test
    fun `parse rejects payloads missing both Bluetooth MAC and complete LAN pair`() {
        val incompletePayloads = listOf(
            "pockethid://pair?v=1&name=MyPC",
            "pockethid://pair?v=1&name=MyPC&ip=192.168.1.50&port=8765",
            "pockethid://pair?v=1&name=MyPC&token=ValidToken1234",
            """{"v":1,"name":"MyPC"}""",
            """{"v":1,"name":"MyPC","ip":"192.168.1.50","port":8765}""",
            """{"v":1,"name":"MyPC","token":"ValidToken1234"}"""
        )
        for (raw in incompletePayloads) {
            assertTrue(
                "Expected Invalid incomplete payload for '$raw'",
                DesktopQrPairing.parse(raw) is QrPairingParseResult.Invalid
            )
        }
    }

    @Test
    fun `findMatchingDeviceIndex prefers case-insensitive MAC match then falls back to exact PC name`() {
        val candidates = listOf(
            "11:22:33:44:55:66" to "LivingRoom-PC",
            "AA:BB:CC:DD:EE:FF" to "Different-Name",
            "99:88:77:66:55:44" to "Workstation-An"
        )

        // 1. MAC match wins even if name matches another entry
        val macWinsPayload = DesktopPairingPayload(
            version = 1,
            pcName = "LivingRoom-PC",
            bluetoothMac = "aa:bb:cc:dd:ee:ff",
            lanHost = null,
            lanPort = 8765,
            lanToken = null
        )
        assertEquals(1, DesktopQrPairing.findMatchingDeviceIndex(macWinsPayload, candidates))

        // 2. Fallback to case-insensitive exact PC name when MAC is absent or not bonded
        val nameFallbackPayload = DesktopPairingPayload(
            version = 1,
            pcName = "workstation-an",
            bluetoothMac = "00:00:00:00:00:01",
            lanHost = "192.168.1.50",
            lanPort = 8765,
            lanToken = "SecretToken1234"
        )
        assertEquals(2, DesktopQrPairing.findMatchingDeviceIndex(nameFallbackPayload, candidates))

        // 3. Returns null when neither MAC nor name matches
        val noMatchPayload = DesktopPairingPayload(
            version = 1,
            pcName = "Unknown-PC",
            bluetoothMac = "FF:FF:FF:FF:FF:FF",
            lanHost = "192.168.1.50",
            lanPort = 8765,
            lanToken = "SecretToken1234"
        )
        assertNull(DesktopQrPairing.findMatchingDeviceIndex(noMatchPayload, candidates))
    }
}
