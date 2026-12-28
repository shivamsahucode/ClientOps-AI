package demo;

import java.net.URI;
import java.net.http.*;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

@SpringBootApplication
@RestController
public class Demo {
    @GetMapping("/checkout")
    ResponseEntity<Void> checkout() {
        return ResponseEntity.status(503).build();
    }

    public static void main(String[] args) throws Exception {
        try (var app = SpringApplication.run(Demo.class, "--server.address=127.0.0.1", "--server.port=0");
             var client = HttpClient.newHttpClient()) {
            int port = app.getEnvironment().getRequiredProperty("local.server.port", Integer.class);
            var uri = URI.create("http://127.0.0.1:" + port + "/checkout");
            var request = HttpRequest.newBuilder(uri).GET().build();
            var response = client.send(request, HttpResponse.BodyHandlers.discarding());
            if (response.statusCode() != 503) throw new IllegalStateException();
        }
    }
}
