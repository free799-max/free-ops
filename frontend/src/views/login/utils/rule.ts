import { reactive } from "vue";
import type { FormRules } from "naive-ui";

/** 密码正则（密码格式应为8-18位数字、字母、符号的任意两种组合） */
export const REGEXP_PWD =
  /^(?![0-9]+$)(?![a-z]+$)(?![A-Z]+$)(?!([^(0-9a-zA-Z)]|[()])+$)(?!^.*[一-龥].*$)([^(0-9a-zA-Z)]|[()]|[a-z]|[A-Z]|[0-9]){8,18}$/;

/** 登录校验 */
const loginRules = reactive<FormRules>({
  password: [
    {
      validator: (_rule, value) => {
        if (value === "") {
          return new Error("请输入密码");
        } else if (!REGEXP_PWD.test(value)) {
          return new Error("密码格式应为8-18位数字、字母、符号的任意两种组合");
        }
        return true;
      },
      trigger: "blur"
    }
  ]
});

export { loginRules };
