// 網頁程式的型別檢查用（src/check_js.py），不會放上網站。
// 頁面用 querySelector 拿元素，TypeScript 不知道是輸入框還是圖形，所以元素與事件目標的屬性不檢查；
// 會檢查的是：沒宣告的名字、打錯的方法、參數個數與型別、重複宣告、不可能成立的比較。
interface Window { [name: string]: any }
interface EventTarget { [name: string]: any }
interface Element {
  [name: string]: any
  setAttribute(name: string, value: string | number | boolean): void
}
// 各頁資料檔（data/*.js、*-data.js）放在 window 上的東西
declare var PREF: any, TWINS: any, SEATS: any, BELL: any, FLOW: any, LOCAL: any, STATIONS: any, EN: any, SCENARIO: any, NEEDLE: any, CLIFFS: any, CAUSAL: any, PERSONAL: any, TURF: any, DRIFT: any, RUNOFF: any, TURNOUT: any, GENDER: any, CAREERS: any, THIRD: any, SNTV: any, FIND: any, FINDER: any;
