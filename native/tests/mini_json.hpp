// Minimal RFC 8259 JSON parser strictly for the C++ oracle test lobe (zero third-party deps).
#ifndef PRISM_NATIVE_TESTS_MINI_JSON_HPP
#define PRISM_NATIVE_TESTS_MINI_JSON_HPP

#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <map>
#include <stdexcept>
#include <string>
#include <variant>
#include <vector>

namespace mini_json {

struct Value {
    using Array = std::vector<Value>;
    using Object = std::map<std::string, Value>;
    std::variant<std::nullptr_t, bool, double, std::string, Array, Object> v;

    bool is_null() const { return std::holds_alternative<std::nullptr_t>(v); }
    bool as_bool() const { return std::get<bool>(v); }
    double as_num() const { return std::get<double>(v); }
    int64_t as_i64() const { return static_cast<int64_t>(std::llround(std::get<double>(v))); }
    const std::string& as_str() const { return std::get<std::string>(v); }
    const Array& as_arr() const { return std::get<Array>(v); }
    const Object& as_obj() const { return std::get<Object>(v); }
    bool has(const std::string& k) const {
        auto it = as_obj().find(k);
        return it != as_obj().end();
    }
    const Value& at(const std::string& k) const { return as_obj().at(k); }
    const Value& operator[](size_t i) const { return as_arr().at(i); }
};

class Parser {
    const std::string& s_;
    size_t p_ = 0;

    void ws() {
        while (p_ < s_.size() && (s_[p_] == ' ' || s_[p_] == '\t' || s_[p_] == '\r' || s_[p_] == '\n')) ++p_;
    }
    char peek() const {
        if (p_ >= s_.size()) throw std::runtime_error("unexpected EOF");
        return s_[p_];
    }
    char get() {
        char c = peek();
        ++p_;
        return c;
    }
    uint32_t hex4() {
        uint32_t r = 0;
        for (int i = 0; i < 4; ++i) {
            char c = get();
            r <<= 4;
            if (c >= '0' && c <= '9') r |= (uint32_t)(c - '0');
            else if (c >= 'a' && c <= 'f') r |= (uint32_t)(c - 'a' + 10);
            else if (c >= 'A' && c <= 'F') r |= (uint32_t)(c - 'A' + 10);
            else throw std::runtime_error("bad hex escape");
        }
        return r;
    }
    static void append_utf8(std::string& out, uint32_t cp) {
        if (cp < 0x80u) out.push_back(static_cast<char>(cp));
        else if (cp < 0x800u) {
            out.push_back(static_cast<char>(0xC0u | (cp >> 6)));
            out.push_back(static_cast<char>(0x80u | (cp & 0x3Fu)));
        } else if (cp < 0x10000u) {
            out.push_back(static_cast<char>(0xE0u | (cp >> 12)));
            out.push_back(static_cast<char>(0x80u | ((cp >> 6) & 0x3Fu)));
            out.push_back(static_cast<char>(0x80u | (cp & 0x3Fu)));
        } else {
            out.push_back(static_cast<char>(0xF0u | (cp >> 18)));
            out.push_back(static_cast<char>(0x80u | ((cp >> 12) & 0x3Fu)));
            out.push_back(static_cast<char>(0x80u | ((cp >> 6) & 0x3Fu)));
            out.push_back(static_cast<char>(0x80u | (cp & 0x3Fu)));
        }
    }
    std::string parse_str() {
        if (get() != '"') throw std::runtime_error("expected '\"'");
        std::string out;
        while (true) {
            char c = get();
            if (c == '"') break;
            if (c == '\\') {
                char e = get();
                switch (e) {
                case '"': out.push_back('"'); break;
                case '\\': out.push_back('\\'); break;
                case '/': out.push_back('/'); break;
                case 'b': out.push_back('\b'); break;
                case 'f': out.push_back('\f'); break;
                case 'n': out.push_back('\n'); break;
                case 'r': out.push_back('\r'); break;
                case 't': out.push_back('\t'); break;
                case 'u': {
                    uint32_t cp = hex4();
                    if (cp >= 0xD800u && cp <= 0xDBFFu) {
                        if (get() != '\\' || get() != 'u') throw std::runtime_error("expected low surrogate");
                        uint32_t lo = hex4();
                        cp = 0x10000u + (((cp - 0xD800u) << 10) | (lo - 0xDC00u));
                    }
                    append_utf8(out, cp);
                    break;
                }
                default: throw std::runtime_error("bad escape");
                }
            } else {
                out.push_back(c);
            }
        }
        return out;
    }
    Value parse_val() {
        ws();
        char c = peek();
        if (c == '"') return Value{parse_str()};
        if (c == '{') {
            get();
            Value::Object obj;
            ws();
            if (peek() == '}') { get(); return Value{std::move(obj)}; }
            while (true) {
                ws();
                std::string k = parse_str();
                ws();
                if (get() != ':') throw std::runtime_error("expected ':'");
                Value v = parse_val();
                obj.emplace(std::move(k), std::move(v));
                ws();
                char sep = get();
                if (sep == '}') break;
                if (sep != ',') throw std::runtime_error("expected ',' or '}'");
            }
            return Value{std::move(obj)};
        }
        if (c == '[') {
            get();
            Value::Array arr;
            ws();
            if (peek() == ']') { get(); return Value{std::move(arr)}; }
            while (true) {
                arr.push_back(parse_val());
                ws();
                char sep = get();
                if (sep == ']') break;
                if (sep != ',') throw std::runtime_error("expected ',' or ']'");
            }
            return Value{std::move(arr)};
        }
        if (c == 't') {
            if (s_.compare(p_, 4, "true") != 0) throw std::runtime_error("bad literal");
            p_ += 4;
            return Value{true};
        }
        if (c == 'f') {
            if (s_.compare(p_, 5, "false") != 0) throw std::runtime_error("bad literal");
            p_ += 5;
            return Value{false};
        }
        if (c == 'n') {
            if (s_.compare(p_, 4, "null") != 0) throw std::runtime_error("bad literal");
            p_ += 4;
            return Value{nullptr};
        }
        char* end = nullptr;
        double num = std::strtod(s_.c_str() + p_, &end);
        if (end == s_.c_str() + p_) throw std::runtime_error("bad number");
        p_ = static_cast<size_t>(end - s_.c_str());
        return Value{num};
    }

public:
    explicit Parser(const std::string& s) : s_(s) {}
    Value parse() {
        Value v = parse_val();
        ws();
        if (p_ != s_.size()) throw std::runtime_error("trailing bytes");
        return v;
    }
};

inline Value parse(const std::string& s) {
    return Parser(s).parse();
}

} // namespace mini_json

#endif // PRISM_NATIVE_TESTS_MINI_JSON_HPP
