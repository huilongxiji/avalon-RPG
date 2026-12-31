-- 仅由可信事件登记。玩家自行填写的 accounts.user_id 不用于授权。
ALTER TABLE admin_users ADD COLUMN platform_user_id VARCHAR(64);
CREATE UNIQUE INDEX admin_users_platform_id ON admin_users(platform_user_id);
-- 过渡版个人密钥不再接受。管理员可重新登录。
DELETE FROM web_sessions;
