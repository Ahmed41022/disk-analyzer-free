#pragma once

#include "../scan/glob.hpp"
#include "dafree/snapshot.hpp"

#include <charconv>
#include <map>
#include <string>
#include <vector>

namespace dafree::snapshot_detail {
// JSON escape digits, UTF-8 masks, and surrogate bounds follow RFC 8259 and Unicode.
// NOLINTBEGIN(cppcoreguidelines-avoid-magic-numbers)
inline void utf8(std::string &out, char32_t cp) {
    if (cp <= 0x7F)
        out.push_back(static_cast<char>(cp));
    else if (cp <= 0x7FF) {
        out.push_back(static_cast<char>(0xC0 | (cp >> 6)));
        out.push_back(static_cast<char>(0x80 | (cp & 63)));
    } else if (cp <= 0xFFFF) {
        out.push_back(static_cast<char>(0xE0 | (cp >> 12)));
        out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 63)));
        out.push_back(static_cast<char>(0x80 | (cp & 63)));
    } else {
        out.push_back(static_cast<char>(0xF0 | (cp >> 18)));
        out.push_back(static_cast<char>(0x80 | ((cp >> 12) & 63)));
        out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 63)));
        out.push_back(static_cast<char>(0x80 | (cp & 63)));
    }
}

struct Json {
    enum class Kind : std::uint8_t { Null, Bool, Number, String, Array, Object };
    Kind kind = Kind::Null;
    bool flag = false;
    std::string text;
    std::vector<Json> array;
    std::map<std::string, Json, std::less<>> object;
    static auto string(std::string_view value) -> Json {
        Json json;
        json.kind = Kind::String;
        json.text = value;
        return json;
    }
    template <class Integer> static auto number(Integer value) -> Json {
        auto json = string(std::to_string(value));
        json.kind = Kind::Number;
        return json;
    }
    static auto boolean(bool value) -> Json {
        Json json;
        json.kind = Kind::Bool;
        json.flag = value;
        return json;
    }
    static auto list() -> Json {
        Json json;
        json.kind = Kind::Array;
        return json;
    }
    static auto record() -> Json {
        Json json;
        json.kind = Kind::Object;
        return json;
    }
    auto at(std::string_view key) const -> const Json & {
        const auto found = object.find(key);
        if (kind != Kind::Object || found == object.end())
            throw CorruptSnapshot("missing snapshot header field: " + std::string(key));
        return found->second;
    }
    auto string_value() const -> const std::string & {
        if (kind != Kind::String)
            throw CorruptSnapshot("snapshot header value must be a string");
        return text;
    }
    auto bool_value() const -> bool {
        if (kind != Kind::Bool)
            throw CorruptSnapshot("snapshot header value must be boolean");
        return flag;
    }
    template <class Integer> auto integer() const -> Integer {
        if (kind != Kind::Number)
            throw CorruptSnapshot("snapshot header value must be an integer");
        Integer result{};
        const auto parsed = std::from_chars(text.data(), text.data() + text.size(), result);
        if (parsed.ec != std::errc{} || parsed.ptr != text.data() + text.size())
            throw CorruptSnapshot("snapshot header integer is out of range");
        return result;
    }
    auto items() const -> const std::vector<Json> & {
        if (kind != Kind::Array)
            throw CorruptSnapshot("snapshot header value must be an array");
        return array;
    }
};

inline void escape(std::string &out, std::string_view value, bool windows) {
    constexpr std::string_view hex = "0123456789abcdef";
    const auto escaped = [&](char32_t cp) {
        out += "\\u";
        for (unsigned shift : {12u, 8u, 4u, 0u})
            out.push_back(hex[(cp >> shift) & 15u]);
    };
    out.push_back('"');
    for (std::size_t offset = 0; offset < value.size();) {
        const auto first = offset;
        const auto cp = detail::next_codepoint(value, offset);
        if (cp == '"' || cp == '\\') {
            out.push_back('\\');
            out.push_back(static_cast<char>(cp));
        } else if (cp < 32)
            escaped(cp);
        else if (cp >= 0x110000)
            escaped(0xDC00 + cp - 0x110000);
        else if (cp >= 0xD800 && cp <= 0xDFFF) {
            if (windows)
                escaped(cp);
            else
                for (const auto byte : value.substr(first, offset - first))
                    escaped(0xDC00 + static_cast<unsigned char>(byte));
        } else
            out.append(value.substr(first, offset - first));
    }
    out.push_back('"');
}

inline void emit(const Json &json, std::string &out, bool windows) {
    switch (json.kind) {
    case Json::Kind::Null:
        out += "null";
        break;
    case Json::Kind::Bool:
        out += json.flag ? "true" : "false";
        break;
    case Json::Kind::Number:
        out += json.text;
        break;
    case Json::Kind::String:
        escape(out, json.text, windows);
        break;
    case Json::Kind::Array:
        out.push_back('[');
        for (std::size_t index = 0; index < json.array.size(); ++index) {
            if (index != 0)
                out.push_back(',');
            emit(json.array[index], out, windows);
        }
        out.push_back(']');
        break;
    case Json::Kind::Object:
        out.push_back('{');
        for (auto it = json.object.begin(); it != json.object.end(); ++it) {
            if (it != json.object.begin())
                out.push_back(',');
            escape(out, it->first, windows);
            out.push_back(':');
            emit(it->second, out, windows);
        }
        out.push_back('}');
        break;
    }
}

class JsonParser {
  public:
    explicit JsonParser(std::string_view input) : input_(input) {}
    auto parse() -> Json {
        auto result = value(0);
        whitespace();
        if (position_ != input_.size())
            fail();
        return result;
    }

  private:
    [[noreturn]] static void fail() { throw CorruptSnapshot("invalid snapshot header JSON"); }
    void whitespace() {
        while (position_ < input_.size() &&
               (input_[position_] == ' ' || input_[position_] == '\t' ||
                input_[position_] == '\n' || input_[position_] == '\r'))
            ++position_;
    }
    auto take(char ch) -> bool {
        whitespace();
        if (position_ == input_.size() || input_[position_] != ch)
            return false;
        ++position_;
        return true;
    }
    void require(char ch) {
        if (!take(ch))
            fail();
    }
    auto hex4() -> char32_t {
        char32_t result = 0;
        for (unsigned index = 0; index < 4; ++index) {
            if (position_ == input_.size())
                fail();
            const char ch = input_[position_++];
            const auto digit = ch >= '0' && ch <= '9'   ? ch - '0'
                               : ch >= 'a' && ch <= 'f' ? ch - 'a' + 10
                               : ch >= 'A' && ch <= 'F' ? ch - 'A' + 10
                                                        : -1;
            if (digit < 0)
                fail();
            result = result * 16 + static_cast<char32_t>(digit);
        }
        return result;
    }
    auto string() -> std::string {
        require('"');
        std::string result;
        while (position_ < input_.size()) {
            const auto first = position_;
            char ch = input_[position_++];
            if (ch == '"')
                return result;
            if (static_cast<unsigned char>(ch) < 32)
                fail();
            if (ch != '\\') {
                position_ = first;
                const auto cp = detail::next_codepoint(input_, position_);
                if (cp >= 0x110000 || (cp >= 0xD800 && cp <= 0xDFFF))
                    fail();
                result.append(input_.substr(first, position_ - first));
                continue;
            }
            if (position_ == input_.size())
                fail();
            ch = input_[position_++];
            switch (ch) {
            case '"':
            case '\\':
            case '/':
                result.push_back(ch);
                break;
            case 'b':
                result.push_back('\b');
                break;
            case 'f':
                result.push_back('\f');
                break;
            case 'n':
                result.push_back('\n');
                break;
            case 'r':
                result.push_back('\r');
                break;
            case 't':
                result.push_back('\t');
                break;
            case 'u': {
                auto cp = hex4();
                if (cp >= 0xD800 && cp <= 0xDBFF && input_.substr(position_, 2) == "\\u") {
                    const auto saved = position_;
                    position_ += 2;
                    const auto low = hex4();
                    if (low >= 0xDC00 && low <= 0xDFFF)
                        cp = 0x10000 + (cp - 0xD800) * 1024 + low - 0xDC00;
                    else
                        position_ = saved;
                }
                utf8(result, cp);
                break;
            }
            default:
                fail();
            }
        }
        fail();
    }
    auto value(unsigned depth) -> Json {
        if (depth > 32 || ++values_ > 262144)
            fail();
        whitespace();
        if (position_ == input_.size())
            fail();
        if (input_[position_] == '"')
            return Json::string(string());
        if (take('{')) {
            auto result = Json::record();
            if (take('}'))
                return result;
            do {
                auto key = string();
                require(':');
                if (!result.object.emplace(std::move(key), value(depth + 1)).second)
                    fail();
            } while (take(','));
            require('}');
            return result;
        }
        if (take('[')) {
            auto result = Json::list();
            if (take(']'))
                return result;
            do {
                result.array.push_back(value(depth + 1));
            } while (take(','));
            require(']');
            return result;
        }
        for (const auto literal : {"true", "false", "null"})
            if (input_.substr(position_, std::char_traits<char>::length(literal)) == literal) {
                position_ += std::char_traits<char>::length(literal);
                return std::string_view(literal) == "null"
                           ? Json{}
                           : Json::boolean(std::string_view(literal) == "true");
            }
        const auto start = position_;
        if (input_[position_] == '-')
            ++position_;
        const auto digits = [&] {
            const auto begin = position_;
            while (position_ < input_.size() && input_[position_] >= '0' &&
                   input_[position_] <= '9')
                ++position_;
            if (begin == position_)
                fail();
        };
        if (position_ < input_.size() && input_[position_] == '0')
            ++position_;
        else
            digits();
        if (position_ < input_.size() && input_[position_] == '.') {
            ++position_;
            digits();
        }
        if (position_ < input_.size() && (input_[position_] == 'e' || input_[position_] == 'E')) {
            ++position_;
            if (position_ < input_.size() && (input_[position_] == '+' || input_[position_] == '-'))
                ++position_;
            digits();
        }
        auto result = Json::string(input_.substr(start, position_ - start));
        result.kind = Json::Kind::Number;
        return result;
    }
    std::string_view input_;
    std::size_t position_ = 0, values_ = 0;
};

inline void restore_posix(Json &json) {
    if (json.kind == Json::Kind::String) {
        std::string decoded;
        for (std::size_t offset = 0; offset < json.text.size();) {
            const auto start = offset;
            const auto cp = detail::next_codepoint(json.text, offset);
            if (cp >= 0xDC80 && cp <= 0xDCFF)
                decoded.push_back(static_cast<char>(cp - 0xDC00));
            else
                decoded.append(json.text.substr(start, offset - start));
        }
        json.text = std::move(decoded);
    }
    for (auto &item : json.array)
        restore_posix(item);
    for (auto &[key, item] : json.object) {
        (void)key;
        restore_posix(item);
    }
}
// NOLINTEND(cppcoreguidelines-avoid-magic-numbers)
} // namespace dafree::snapshot_detail
