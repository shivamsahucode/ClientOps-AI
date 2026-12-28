DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid='orders'::regclass
                   AND conname='orders_workspace_check') THEN
        ALTER TABLE orders DROP CONSTRAINT orders_tenant_check,
            ADD CONSTRAINT orders_workspace_check
            CHECK (tenant IN ('north','south') OR tenant ~ '^org_[0-9a-f]{32}$');
    END IF;
END $$;
