package local.stock;

import java.util.Map;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

@SpringBootApplication
@RestController
public class Inventory {
    private static final int STOCK_DELTA = 2;
    private int stock = 10;

    public static void main(String[] args) {
        SpringApplication.run(Inventory.class, args);
    }

    @PostMapping("/dispatch")
    public synchronized ResponseEntity<Map<String, Integer>> dispatch() {
        if (stock <= 0) return ResponseEntity.status(409).body(Map.of("stock", stock));
        int before = stock;
        stock -= STOCK_DELTA;
        int delta = before - stock;
        return ResponseEntity.status(delta == 1 ? 200 : 409)
            .body(Map.of("stock", stock, "stock_delta", delta));
    }
}
