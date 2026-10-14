import { http } from "@/utils/http";

/** 后端统一响应格式 */
type BackendResult<T = any> = {
  code: number;
  message: string;
  data: T;
};

export type UserResult = {
  success: boolean;
  data: {
    /** 头像 */
    avatar: string;
    /** 用户名 */
    username: string;
    /** 昵称 */
    nickname: string;
    /** 当前登录用户的角色 */
    roles: Array<string>;
    /** 按钮级别权限 */
    permissions: Array<string>;
    /** 菜单级别权限（允许的路由 name 列表，`["*"]` 表示全部） */
    menus: Array<string>;
    /** `token` */
    accessToken: string;
    /** 用于调用刷新`accessToken`的接口时所需的`token` */
    refreshToken: string;
    /** `accessToken`的过期时间（格式'xxxx/xx/xx xx:xx:xx'） */
    expires: Date;
  };
};

export type RefreshTokenResult = {
  success: boolean;
  data: {
    accessToken: string;
    refreshToken: string;
    expires: Date;
  };
};

/** 从 JWT payload 解析过期时间 */
function decodeExp(token: string): Date {
  try {
    const payload = JSON.parse(atob(token.split(".")[1]));
    return new Date(payload.exp * 1000);
  } catch {
    return new Date(Date.now() + 12 * 3600 * 1000);
  }
}

/** 登录（成功后拉取用户信息，合并为模板期望的结构） */
export const getLogin = (data?: object): Promise<UserResult> => {
  return http
    .request<BackendResult>("post", "/api/auth/login/", { data })
    .then(res => {
      if (res.code !== 0) return { success: false, data: {} as any };
      const { accessToken, refreshToken, username, nickname } = res.data;
      const base = {
        avatar: "",
        username,
        nickname: nickname || username,
        roles: [] as string[],
        permissions: [] as string[],
        menus: [] as string[],
        accessToken,
        refreshToken,
        expires: decodeExp(accessToken)
      };
      // 拉取角色与按钮级权限
      return http
        .request<BackendResult>("get", "/api/auth/user-info/", {
          headers: { Authorization: `Bearer ${accessToken}` }
        })
        .then(info => {
          if (info.code === 0) {
            base.nickname = info.data.nickname || base.nickname;
            base.roles = info.data.roles ?? [];
            base.menus = info.data.menus ?? [];
            // perms: {model_code: {view, add, change, delete}} 拍平为按钮权限
            const perms: string[] = [];
            if (info.data.is_superuser) {
              perms.push("*:*:*");
            } else {
              Object.entries(info.data.perms ?? {}).forEach(
                ([model, p]: [string, any]) => {
                  if (p.view) perms.push(`cmdb:${model}:view`);
                  if (p.add) perms.push(`cmdb:${model}:add`);
                  if (p.change) perms.push(`cmdb:${model}:change`);
                  if (p.delete) perms.push(`cmdb:${model}:delete`);
                }
              );
            }
            base.permissions = perms;
          }
          return { success: true, data: base };
        })
        .catch(() => ({ success: true, data: base }));
    });
};

/** 刷新`token` */
export const refreshTokenApi = (data?: {
  refreshToken?: string;
}): Promise<RefreshTokenResult> => {
  return http
    .request<BackendResult>("post", "/api/auth/refresh/", {
      data: { refresh: data?.refreshToken }
    })
    .then(res => ({
      success: res.code === 0,
      data: {
        accessToken: res.data.accessToken,
        refreshToken: res.data.refreshToken,
        expires: decodeExp(res.data.accessToken)
      }
    }));
};

// ---------------- API Key ----------------

export interface ApiKey {
  id: number;
  name: string;
  /** 密钥前缀，如 fok_ab12cd34 */
  prefix: string;
  is_active: boolean;
  /** 过期时间，`null` 表示永不过期 */
  expires_at: string | null;
  last_used_at: string | null;
  created_at: string;
}

/** API Key 列表（分页） */
export const getApiKeys = (params?: { page?: number; page_size?: number }) =>
  http.get<BackendResult<{ total: number; list: ApiKey[] }>, any>(
    "/api/api-keys/",
    { params }
  );

/** 创建 API Key（响应 data 中额外携带仅此一次可见的明文 `key`） */
export const createApiKey = (data: {
  name: string;
  expires_at?: string | null;
}) =>
  http.post<BackendResult<ApiKey & { key: string }>, any>("/api/api-keys/", {
    data
  });

/** 删除 API Key */
export const deleteApiKey = (id: number) =>
  http.request<BackendResult>("delete", `/api/api-keys/${id}/`);
