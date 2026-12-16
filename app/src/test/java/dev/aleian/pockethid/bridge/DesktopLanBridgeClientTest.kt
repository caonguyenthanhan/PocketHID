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
}
