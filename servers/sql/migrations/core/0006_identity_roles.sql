-- 已有角色按权限归并。未绑定的旧账号只能由维护者为其首次绑定玩家。
ALTER TABLE admin_users ADD COLUMN openid VARCHAR(64)
    CHECK (openid IS NULL OR (length(openid) BETWEEN 1 AND 64 AND trim(openid) = openid));
CREATE UNIQUE INDEX admin_users_openid ON admin_users(openid);
UPDATE admin_users SET role = CASE WHEN role IN ('admin', 'super') THEN 'admin' ELSE 'user' END;

-- 避免旧会话随角色归并取得管理员能力。保留旧凭据摘要用于审计，不再接受共享令牌。
DELETE FROM web_sessions;
UPDATE service_tokens SET revoked = 1;
