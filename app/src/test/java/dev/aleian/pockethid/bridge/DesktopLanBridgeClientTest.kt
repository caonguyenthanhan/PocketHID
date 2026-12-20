package dev.aleian.pockethid.bridge

import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.BufferedInputStream
import java.io.ByteArrayOutputStream
import java.net.InetAddress
import java.net.ServerSocket
import java.util.Locale
import java.util.concurrent.atomic.AtomicReference

class DesktopLanBridgeClientTest {

    @Test
    fun `isAllowedLocalHost accepts loopback RFC1918 link-local and valid mDNS local hosts`() {
        val allowedHosts = listOf(
            "localhost",
            "LOCALHOST",
            "  localhost  ",
            "::1",
            "[::1]",
            "127.0.0.1",
            "127.255.255.254",
            "10.0.0.1",
            "10.255.255.254",
            "172.16.0.1",
            "172.24.10.5",
            "172.31.255.254",
            "192.168.0.1",
            "192.168.1.42",
            "192.168.255.254",
            "169.254.0.1",
            "169.254.169.254",
            "my-pc.local",
            "StudioMac01.local",
            "a.local"
        )

        for (host in allowedHosts) {
            assertTrue("Expected host to be allowed: '$host'", DesktopLanBridgeClient.isAllowedLocalHost(host))
        }
    }

    @Test
    fun `isAllowedLocalHost rejects public IPs boundary escapes domains schemes and malformed input`() {
        val rejectedHosts = listOf(
            "",
            "   ",
            "8.8.8.8",
            "1.1.1.1",
            "0.0.0.0",
            "172.15.255.255",
            "172.32.0.1",
            "192.167.1.1",
            "192.169.1.1",
            "169.253.0.1",
            "169.255.0.1",
            "example.com",
            "google.com",
            "sub.host.local",
            "evil.com.local",
            ".local",
            "-bad.local",
            "bad-.local",
            "bad_host.local",
            "my-pc.local.",
            "my-pc.local.com",
            "http://192.168.1.1",
            "https://localhost",
            "192.168.1.1/health",
            "192.168.1.1:8765",
            "user@192.168.1.1",
            "192.168.1.1?x=1",
            "192.168.1.1#frag",
            "192.168.1.256",
            "192.168.1",
            "010.0.0.1",
            "[192.168.1.1]",
            "[::1",
            "::1]",
            "::ffff:8.8.8.8",
            "[::ffff:127.0.0.1]",
            "192.168.1.1\r\nHost: evil.com"
        )

        for (host in rejectedHosts) {
            assertFalse("Expected host to be rejected: '$host'", DesktopLanBridgeClient.isAllowedLocalHost(host))
        }
    }

    @Test
    fun `validateConfig checks host port range and non-blank safe token`() {
        assertNull(DesktopLanBridgeClient.validateConfig("192.168.1.20", 8765, "secret-token"))
        assertNull(DesktopLanBridgeClient.validateConfig("my-pc.local", 1024, "abc"))
        assertNull(DesktopLanBridgeClient.validateConfig("::1", 65535, "abc"))

        assertNotNull(DesktopLanBridgeClient.validateConfig("8.8.8.8", 8765, "secret"))
        assertNotNull(DesktopLanBridgeClient.validateConfig("192.168.1.20", 80, "secret"))
        assertNotNull(DesktopLanBridgeClient.validateConfig("192.168.1.20", 1023, "secret"))
        assertNotNull(DesktopLanBridgeClient.validateConfig("192.168.1.20", 65536, "secret"))
        assertNotNull(DesktopLanBridgeClient.validateConfig("192.168.1.20", 8765, ""))
        assertNotNull(DesktopLanBridgeClient.validateConfig("192.168.1.20", 8765, "   "))
        assertNotNull(DesktopLanBridgeClient.validateConfig("192.168.1.20", 8765, "bad\ntoken"))
    }

    @Test
    fun `buildJsonTextPayload preserves Vietnamese Unicode and escapes special characters`() {
        val input = "Xin chào Việt Nam!\n\"Test\"\\dir\t\r\u0007"
        val json = DesktopLanBridgeClient.buildJsonTextPayload(input, autoCommands = true)
        assertEquals(
            "{\"text\":\"Xin chào Việt Nam!\\n\\\"Test\\\"\\\\dir\\t\\r\\u0007\",\"auto_commands\":true}",
            json
        )

        val jsonFalse = DesktopLanBridgeClient.buildJsonTextPayload("Tiếng Việt có dấu", autoCommands = false)
        assertEquals(
            "{\"text\":\"Tiếng Việt có dấu\",\"auto_commands\":false}",
            jsonFalse
        )
    }

    @Test
    fun `checkHealth toggleRecording and sendUnicodeText work end-to-end against loopback server`() = runBlocking {
        val captured = AtomicReference<CapturedHttpRequest?>()

        // 1. GET /health -> 200 OK
        withStubServer(
            responseStatus = "200 OK",
            responseBody = "{\"status\":\"ok\"}",
            captured = captured
        ) { port ->
            val result = DesktopLanBridgeClient.checkHealth("127.0.0.1", port, "tok-123")
            assertTrue("Expected Success but got $result", result is BridgeResult.Success)
            assertEquals("{\"status\":\"ok\"}", (result as BridgeResult.Success).message)
            val req = captured.get()
            assertNotNull(req)
            assertEquals("GET", req!!.method)
            assertEquals("/health", req.path)
            assertEquals("tok-123", req.headers["x-pockethid-token"])
        }

        // 2. POST /trigger/toggle -> 200 OK
        captured.set(null)
        withStubServer(
            responseStatus = "200 OK",
            responseBody = "{\"recording\":true}",
            captured = captured
        ) { port ->
            val result = DesktopLanBridgeClient.toggleRecording("127.0.0.1", port, "tok-456")
            assertTrue("Expected Success but got $result", result is BridgeResult.Success)
            val req = captured.get()
            assertNotNull(req)
            assertEquals("POST", req!!.method)
            assertEquals("/trigger/toggle", req.path)
            assertEquals("tok-456", req.headers["x-pockethid-token"])
        }

        // 3. POST /inject/text with Vietnamese Unicode -> 200 OK
        captured.set(null)
        val vnText = "Xin chào Việt Nam!\n\"Test\""
        withStubServer(
            responseStatus = "200 OK",
            responseBody = "{\"injected\":true}",
            captured = captured
        ) { port ->
            val result = DesktopLanBridgeClient.sendUnicodeText(
                host = "127.0.0.1",
                port = port,
                token = "tok-789",
                text = vnText,
                autoCommands = true
            )
            assertTrue("Expected Success but got $result", result is BridgeResult.Success)
            val req = captured.get()
            assertNotNull(req)
            assertEquals("POST", req!!.method)
            assertEquals("/inject/text", req.path)
            assertEquals("tok-789", req.headers["x-pockethid-token"])
            assertTrue(req.headers["content-type"]?.contains("application/json") == true)
            assertEquals(DesktopLanBridgeClient.buildJsonTextPayload(vnText, autoCommands = true), req.body)
        }

        // 4. Non-200 failure handling (401 Unauthorized)
        captured.set(null)
        withStubServer(
            responseStatus = "401 Unauthorized",
            responseBody = "{\"error\":\"invalid token\"}",
            captured = captured
        ) { port ->
            val result = DesktopLanBridgeClient.toggleRecording("127.0.0.1", port, "wrong-token")
            assertTrue("Expected Failure but got $result", result is BridgeResult.Failure)
            val failure = result as BridgeResult.Failure
            assertTrue(failure.reason.contains("401"))
            assertTrue(failure.reason.contains("invalid token"))
        }
    }

    @Test
    fun `public host request fails validation without making a network call`() = runBlocking {
        val result = DesktopLanBridgeClient.checkHealth("8.8.8.8", 8765, "tok-123")
        assertTrue(result is BridgeResult.Failure)
        assertTrue((result as BridgeResult.Failure).reason.contains("local", ignoreCase = true))

        val regResult = DesktopLanBridgeClient.registerPhoneMic("8.8.8.8", 8765, "tok-123", "Pixel")
        assertTrue(regResult is BridgeResult.Failure)
        assertTrue((regResult as BridgeResult.Failure).reason.contains("local", ignoreCase = true))

        val pollResult = DesktopLanBridgeClient.pollPhoneCommand("8.8.8.8", 8765, "tok-123", timeoutSec = 5)
        assertTrue(pollResult is PhonePollCommand.Error)
        assertTrue((pollResult as PhonePollCommand.Error).reason.contains("local", ignoreCase = true))
    }

    @Test
    fun `buildRegisterPayload escapes special characters and preserves Unicode`() {
        assertEquals(
            "{\"device_name\":\"Pixel 9 Pro\"}",
            DesktopLanBridgeClient.buildRegisterPayload("Pixel 9 Pro")
        )
        assertEquals(
            "{\"device_name\":\"Điện thoại \\\"An\\\"\\\\1\\n\"}",
            DesktopLanBridgeClient.buildRegisterPayload("Điện thoại \"An\"\\1\n")
        )
    }

    @Test
    fun `buildPhoneStatusPayload formats defaults and escapes Vietnamese partial text and errors`() {
        assertEquals(
            "{\"state\":\"idle\",\"partial_text\":\"\",\"error\":\"\"}",
            DesktopLanBridgeClient.buildPhoneStatusPayload("idle")
        )
        assertEquals(
            "{\"state\":\"listening\",\"partial_text\":\"Xin chào \\\"PC\\\"\",\"error\":\"\"}",
            DesktopLanBridgeClient.buildPhoneStatusPayload(
                state = "listening",
                partialText = "Xin chào \"PC\""
            )
        )
        assertEquals(
            "{\"state\":\"error\",\"partial_text\":\"\",\"error\":\"Mic\\nfailed\"}",
            DesktopLanBridgeClient.buildPhoneStatusPayload(
                state = "error",
                error = "Mic\nfailed"
            )
        )
    }

    @Test
    fun `parsePollCommandResponse handles start_voice stop_voice noop and error cases`() {
        assertEquals(
            PhonePollCommand.StartVoice("vi"),
            DesktopLanBridgeClient.parsePollCommandResponse(
                "{\"ok\":true,\"command\":\"start_voice\",\"language\":\"vi\"}"
            )
        )
        assertEquals(
            PhonePollCommand.StartVoice("en"),
            DesktopLanBridgeClient.parsePollCommandResponse(
                "{ \"ok\": true, \"command\": \"start_voice\", \"language\": \"EN\" }"
            )
        )
        assertEquals(
            PhonePollCommand.StartVoice("auto"),
            DesktopLanBridgeClient.parsePollCommandResponse(
                "{\"ok\":true,\"command\":\"start_voice\"}"
            )
        )
        assertEquals(
            PhonePollCommand.StopVoice,
            DesktopLanBridgeClient.parsePollCommandResponse(
                "{\"ok\":true,\"command\":\"stop_voice\"}"
            )
        )
        assertEquals(
            PhonePollCommand.Noop,
            DesktopLanBridgeClient.parsePollCommandResponse(
                "{\"ok\":true,\"command\":\"noop\",\"meta\":{\"seq\":1}}"
            )
        )

        val rejected = DesktopLanBridgeClient.parsePollCommandResponse(
            "{\"ok\":false,\"error\":\"invalid token\"}"
        )
        assertTrue(rejected is PhonePollCommand.Error)
        assertEquals("invalid token", (rejected as PhonePollCommand.Error).reason)

        assertTrue(DesktopLanBridgeClient.parsePollCommandResponse("") is PhonePollCommand.Error)
        assertTrue(DesktopLanBridgeClient.parsePollCommandResponse("{invalid") is PhonePollCommand.Error)
        assertTrue(DesktopLanBridgeClient.parsePollCommandResponse("{\"ok\":true}") is PhonePollCommand.Error)
        assertTrue(
            DesktopLanBridgeClient.parsePollCommandResponse(
                "{\"ok\":true,\"command\":\"unknown_cmd\"}"
            ) is PhonePollCommand.Error
        )
    }

    @Test
    fun `parseDiscoveryResponse accepts private LAN replies and rejects public IPs or invalid payloads`() {
        val validJson = "{\"app\":\"PocketHID-Desktop\",\"name\":\"WIN11-WORKSTATION\",\"port\":8765,\"version\":\"1.2.0\"}"

        val desktop = DesktopLanBridgeClient.parseDiscoveryResponse(validJson, "192.168.1.42")
        assertNotNull(desktop)
        assertEquals("192.168.1.42", desktop!!.host)
        assertEquals(8765, desktop.port)
        assertEquals("WIN11-WORKSTATION", desktop.name)

        // Loopback & RFC1918 10.x allowed
        val localDesktop = DesktopLanBridgeClient.parseDiscoveryResponse(validJson, "10.0.0.15")
        assertNotNull(localDesktop)
        assertEquals("10.0.0.15", localDesktop!!.host)

        // Strictly reject public IPs
        assertNull(DesktopLanBridgeClient.parseDiscoveryResponse(validJson, "8.8.8.8"))
        assertNull(DesktopLanBridgeClient.parseDiscoveryResponse(validJson, "1.1.1.1"))
        assertNull(DesktopLanBridgeClient.parseDiscoveryResponse(validJson, "example.com"))

        // Reject wrong app identifier
        assertNull(
            DesktopLanBridgeClient.parseDiscoveryResponse(
                "{\"app\":\"OtherApp\",\"name\":\"PC\",\"port\":8765}",
                "192.168.1.42"
            )
        )

        // Reject out-of-range ports
        assertNull(
            DesktopLanBridgeClient.parseDiscoveryResponse(
                "{\"app\":\"PocketHID-Desktop\",\"name\":\"PC\",\"port\":80}",
                "192.168.1.42"
            )
        )
        assertNull(
            DesktopLanBridgeClient.parseDiscoveryResponse(
                "{\"app\":\"PocketHID-Desktop\",\"name\":\"PC\",\"port\":70000}",
                "192.168.1.42"
            )
        )

        // Reject malformed JSON
        assertNull(DesktopLanBridgeClient.parseDiscoveryResponse("not-json", "192.168.1.42"))
    }

    @Test
    fun `phone register poll status and unregister work end-to-end against loopback server`() = runBlocking {
        val captured = AtomicReference<CapturedHttpRequest?>()

        // 1. POST /phone/register
        withStubServer(
            responseStatus = "200 OK",
            responseBody = "{\"ok\":true,\"registered\":true}",
            captured = captured
        ) { port ->
            val result = DesktopLanBridgeClient.registerPhoneMic("127.0.0.1", port, "tok-desk", "Pixel 9")
            assertTrue("Expected Success but got $result", result is BridgeResult.Success)
            val req = captured.get()
            assertNotNull(req)
            assertEquals("POST", req!!.method)
            assertEquals("/phone/register", req.path)
            assertEquals("tok-desk", req.headers["x-pockethid-token"])
            assertEquals(DesktopLanBridgeClient.buildRegisterPayload("Pixel 9"), req.body)
        }

        // 2. GET /phone/poll -> start_voice
        captured.set(null)
        withStubServer(
            responseStatus = "200 OK",
            responseBody = "{\"ok\":true,\"command\":\"start_voice\",\"language\":\"vi\"}",
            captured = captured
        ) { port ->
            val cmd = DesktopLanBridgeClient.pollPhoneCommand("127.0.0.1", port, "tok-desk", timeoutSec = 10)
            assertEquals(PhonePollCommand.StartVoice("vi"), cmd)
            val req = captured.get()
            assertNotNull(req)
            assertEquals("GET", req!!.method)
            assertEquals("/phone/poll?timeout=10", req.path)
            assertEquals("tok-desk", req.headers["x-pockethid-token"])
        }

        // 3. GET /phone/poll -> stop_voice
        captured.set(null)
        withStubServer(
            responseStatus = "200 OK",
            responseBody = "{\"ok\":true,\"command\":\"stop_voice\"}",
            captured = captured
        ) { port ->
            val cmd = DesktopLanBridgeClient.pollPhoneCommand("127.0.0.1", port, "tok-desk", timeoutSec = 20)
            assertEquals(PhonePollCommand.StopVoice, cmd)
            assertEquals("/phone/poll?timeout=20", captured.get()!!.path)
        }

        // 4. GET /phone/poll -> noop
        captured.set(null)
        withStubServer(
            responseStatus = "200 OK",
            responseBody = "{\"ok\":true,\"command\":\"noop\"}",
            captured = captured
        ) { port ->
            val cmd = DesktopLanBridgeClient.pollPhoneCommand("127.0.0.1", port, "tok-desk")
            assertEquals(PhonePollCommand.Noop, cmd)
        }

        // 5. POST /phone/status with Vietnamese partial_text
        captured.set(null)
        withStubServer(
            responseStatus = "200 OK",
            responseBody = "{\"ok\":true}",
            captured = captured
        ) { port ->
            val res = DesktopLanBridgeClient.reportPhoneStatus(
                host = "127.0.0.1",
                port = port,
                token = "tok-desk",
                state = "listening",
                partialText = "Đang nói tiếng Việt"
            )
            assertTrue("Expected Success but got $res", res is BridgeResult.Success)
            val req = captured.get()
            assertNotNull(req)
            assertEquals("POST", req!!.method)
            assertEquals("/phone/status", req.path)
            assertEquals("tok-desk", req.headers["x-pockethid-token"])
            assertEquals(
                DesktopLanBridgeClient.buildPhoneStatusPayload("listening", "Đang nói tiếng Việt", ""),
                req.body
            )
        }

        // 6. POST /phone/unregister
        captured.set(null)
        withStubServer(
            responseStatus = "200 OK",
            responseBody = "{\"ok\":true}",
            captured = captured
        ) { port ->
            val res = DesktopLanBridgeClient.unregisterPhoneMic("127.0.0.1", port, "tok-desk")
            assertTrue("Expected Success but got $res", res is BridgeResult.Success)
            val req = captured.get()
            assertNotNull(req)
            assertEquals("POST", req!!.method)
            assertEquals("/phone/unregister", req.path)
            assertEquals("{}", req.body)
        }
    }

    private data class CapturedHttpRequest(
        val method: String,
        val path: String,
        val headers: Map<String, String>,
        val body: String
    )

    private suspend fun withStubServer(
        responseStatus: String,
        responseBody: String,
        captured: AtomicReference<CapturedHttpRequest?>,
        block: suspend (port: Int) -> Unit
    ) {
        val serverSocket = ServerSocket(0, 5, InetAddress.getByName("127.0.0.1"))
        serverSocket.soTimeout = 5_000
        val worker = Thread {
            try {
                serverSocket.accept().use { socket ->
                    socket.soTimeout = 3_000
                    val input = BufferedInputStream(socket.getInputStream())
                    val headerText = readHeaders(input)
                    val lines = headerText.split("\r\n")
                    val requestLineParts = lines.firstOrNull().orEmpty().split(" ")
                    val method = requestLineParts.getOrNull(0).orEmpty()
                    val path = requestLineParts.getOrNull(1).orEmpty()

                    val headers = mutableMapOf<String, String>()
                    for (line in lines.drop(1)) {
                        val idx = line.indexOf(':')
                        if (idx > 0) {
                            val key = line.substring(0, idx).trim().lowercase(Locale.ROOT)
                            val value = line.substring(idx + 1).trim()
                            headers[key] = value
                        }
                    }

                    val contentLength = headers["content-length"]?.toIntOrNull() ?: 0
                    val bodyBytes = ByteArray(contentLength)
                    var offset = 0
                    while (offset < contentLength) {
                        val read = input.read(bodyBytes, offset, contentLength - offset)
                        if (read <= 0) break
                        offset += read
                    }
                    val body = String(bodyBytes, 0, offset, Charsets.UTF_8)

                    captured.set(CapturedHttpRequest(method, path, headers, body))

                    val responseBytes = responseBody.toByteArray(Charsets.UTF_8)
                    val rawResponse = buildString {
                        append("HTTP/1.1 ").append(responseStatus).append("\r\n")
                        append("Content-Type: application/json; charset=utf-8\r\n")
                        append("Content-Length: ").append(responseBytes.size).append("\r\n")
                        append("Connection: close\r\n")
                        append("\r\n")
                    }.toByteArray(Charsets.UTF_8)

                    val out = socket.getOutputStream()
                    out.write(rawResponse)
                    out.write(responseBytes)
                    out.flush()
                }
            } catch (_: Exception) {
                // Socket closed or timed out
            }
        }.apply {
            isDaemon = true
            start()
        }

        try {
            block(serverSocket.localPort)
        } finally {
            serverSocket.close()
            worker.join(2_000)
        }
    }

    private fun readHeaders(input: BufferedInputStream): String {
        val out = ByteArrayOutputStream()
        var matched = 0
        while (true) {
            val b = input.read()
            if (b == -1) break
            out.write(b)
            matched = when {
                matched == 0 && b == '\r'.code -> 1
                matched == 1 && b == '\n'.code -> 2
                matched == 2 && b == '\r'.code -> 3
                matched == 3 && b == '\n'.code -> 4
                b == '\r'.code -> 1
                else -> 0
            }
            if (matched == 4) break
        }
        return out.toString(Charsets.UTF_8.name()).removeSuffix("\r\n\r\n")
    }

    @Test
    fun `rc7 p0-06 mid-write IOException marks transportSent true and blocks HID fallback`() {
        val result = DesktopLanBridgeClient.executePostWithCustomWriterForTest(
            openStream = {
                object : java.io.OutputStream() {
                    override fun write(b: Int) {
                        throw java.io.IOException("Broken pipe mid-write")
                    }
                    override fun write(b: ByteArray, off: Int, len: Int) {
                        throw java.io.IOException("Broken pipe mid-write")
                    }
                }
            },
            payloadBytes = "{\"text\":\"test\"}".toByteArray(Charsets.UTF_8)
        )
        assertTrue(result is BridgeResult.Failure)
        val failure = result as BridgeResult.Failure
        assertTrue(failure.transportSent)
        assertFalse(failure.canFallbackToHid)
    }

    @Test
    fun `rc7 p0-06 mid-flush SocketTimeoutException marks transportSent true and blocks HID fallback`() {
        val result = DesktopLanBridgeClient.executePostWithCustomWriterForTest(
            openStream = {
                object : java.io.OutputStream() {
                    override fun write(b: Int) {}
                    override fun write(b: ByteArray, off: Int, len: Int) {}
                    override fun flush() {
                        throw java.net.SocketTimeoutException("Timed out during flush")
                    }
                }
            },
            payloadBytes = "{\"text\":\"test\"}".toByteArray(Charsets.UTF_8)
        )
        assertTrue(result is BridgeResult.Failure)
        val failure = result as BridgeResult.Failure
        assertTrue(failure.transportSent)
        assertFalse(failure.canFallbackToHid)
    }

    @Test
    fun `rc7 p0-06 ConnectException before write leaves transportSent false and allows HID fallback`() {
        val result = DesktopLanBridgeClient.executePostWithCustomWriterForTest(
            openStream = {
                throw java.net.ConnectException("Connection refused before write")
            },
            payloadBytes = "{\"text\":\"test\"}".toByteArray(Charsets.UTF_8)
        )
        assertTrue(result is BridgeResult.Failure)
        val failure = result as BridgeResult.Failure
        assertFalse(failure.transportSent)
        assertTrue(failure.canFallbackToHid)
    }

    @Test
    fun `rc8 p0-06 ConnectException during write marks transportSent true and blocks HID fallback`() {
        val result = DesktopLanBridgeClient.executePostWithCustomWriterForTest(
            openStream = {
                object : java.io.OutputStream() {
                    override fun write(b: Int) {
                        throw java.net.ConnectException("ConnectException during write")
                    }
                    override fun write(b: ByteArray, off: Int, len: Int) {
                        throw java.net.ConnectException("ConnectException during write")
                    }
                }
            },
            payloadBytes = "{\"text\":\"test\"}".toByteArray(Charsets.UTF_8)
        )
        assertTrue(result is BridgeResult.Failure)
        val failure = result as BridgeResult.Failure
        assertTrue(failure.transportSent)
        assertFalse(failure.canFallbackToHid)
    }

    @Test
    fun `rc8 p0-06 ConnectException during flush marks transportSent true and blocks HID fallback`() {
        val result = DesktopLanBridgeClient.executePostWithCustomWriterForTest(
            openStream = {
                object : java.io.OutputStream() {
                    override fun write(b: Int) {}
                    override fun write(b: ByteArray, off: Int, len: Int) {}
                    override fun flush() {
                        throw java.net.ConnectException("ConnectException during flush")
                    }
                }
            },
            payloadBytes = "{\"text\":\"test\"}".toByteArray(Charsets.UTF_8)
        )
        assertTrue(result is BridgeResult.Failure)
        val failure = result as BridgeResult.Failure
        assertTrue(failure.transportSent)
        assertFalse(failure.canFallbackToHid)
    }

    @Test
    fun `rc8 p0-06 SocketTimeoutException before write leaves transportSent false and allows HID fallback`() {
        val result = DesktopLanBridgeClient.executePostWithCustomWriterForTest(
            openStream = {
                throw java.net.SocketTimeoutException("Connect timed out before write")
            },
            payloadBytes = "{\"text\":\"test\"}".toByteArray(Charsets.UTF_8)
        )
        assertTrue(result is BridgeResult.Failure)
        val failure = result as BridgeResult.Failure
        assertFalse(failure.transportSent)
        assertTrue(failure.canFallbackToHid)
    }

    @Test
    fun `rc7 canceled phone status payload preserves explicit canceled state and session id`() {
        val payload = DesktopLanBridgeClient.buildPhoneStatusPayload(
            state = "canceled",
            sessionId = "lan-99"
        )
        val parsed = DesktopLanBridgeClient.parseFlatJsonObject(payload)
        assertNotNull(parsed)
        assertEquals("canceled", parsed!!["state"])
        assertEquals("lan-99", parsed["session_id"])
    }
}
